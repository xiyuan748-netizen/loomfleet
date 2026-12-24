// Command loomfleet-peer carries one approved phone's messages over a direct
// WebRTC data channel. The controller owns its pipes, lifetime and permissions.
// There is no local control socket, packet forwarding or generic stream API.
package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/pion/ice/v4"
	"github.com/pion/webrtc/v4"
)

const (
	maxRequest   = 48 << 10
	maxResult    = 8 << 20
	fragment     = 12 << 10
	channelLabel = "loomfleet-phone-v1"
)

var denied = errors.New("invalid direct link message")

type instruction struct {
	Op     string          `json:"op"`
	STUN   string          `json:"stun,omitempty"`
	Local  bool            `json:"local,omitempty"`
	SDP    string          `json:"sdp,omitempty"`
	Result json.RawMessage `json:"result,omitempty"`
}

type request struct {
	ID   uint32          `json:"id"`
	Body json.RawMessage `json:"body"`
}

type notify map[string]any

func receive(src *bufio.Scanner) (instruction, error) {
	var message instruction
	if !src.Scan() {
		return message, io.EOF
	}
	dec := json.NewDecoder(bytes.NewReader(src.Bytes()))
	dec.DisallowUnknownFields()
	if dec.Decode(&message) != nil || dec.Decode(new(any)) != io.EOF {
		return message, denied
	}
	return message, nil
}

// All accepted operations have a matching server-side permission check. Drop
// unknown frames before they reach controller dispatch, including operator calls.
func parseRequest(data []byte) (request, error) {
	var envelope request
	if len(data) > maxRequest || json.Unmarshal(data, &envelope) != nil || envelope.ID == 0 {
		return request{}, denied
	}
	var action struct {
		Op string `json:"op"`
	}
	if json.Unmarshal(envelope.Body, &action) != nil {
		return request{}, denied
	}
	switch action.Op {
	case "board", "pair", "leave", "start", "columns", "preview", "hold", "cancel":
		return envelope, nil
	}
	return request{}, denied
}

func validSTUN(target string) bool {
	if target == "" {
		return true
	}
	if !strings.HasPrefix(target, "stun:") || len(target) > 270 || strings.ContainsAny(target, "/?#@% \t\r\n") {
		return false
	}
	host, port, err := net.SplitHostPort(strings.TrimPrefix(target, "stun:"))
	n, e := strconv.Atoi(port)
	return err == nil && host != "" && e == nil && n > 0 && n <= 65535
}

func validateAnswer(sdp string, local bool) error {
	if len(sdp) > 24576 || !strings.HasPrefix(sdp, "v=0\r\n") || strings.ContainsAny(sdp, "\x00") {
		return denied
	}
	channels, candidates := 0, 0
	for _, line := range strings.Split(strings.ReplaceAll(sdp, "\r\n", "\n"), "\n") {
		switch {
		case strings.HasPrefix(line, "m="):
			parts := strings.Fields(line)
			if len(parts) != 4 || parts[0] != "m=application" || parts[2] != "UDP/DTLS/SCTP" || parts[3] != "webrtc-datachannel" {
				return denied
			}
			channels++
		case strings.HasPrefix(line, "a=candidate:"):
			candidates++
			c, err := ice.UnmarshalCandidate(strings.TrimPrefix(line, "a=candidate:"))
			if err != nil || (c.Type() != ice.CandidateTypeHost && c.Type() != ice.CandidateTypeServerReflexive) || !c.NetworkType().IsUDP() || (c.Component() != 1 && c.Component() != 2) || c.Port() < 1 || c.Port() > 65535 {
				return denied
			}
			ip := net.ParseIP(c.Address())
			if ip == nil || (local && !ip.IsLoopback()) || (!local && !ip.IsGlobalUnicast()) {
				return denied
			}
		}
	}
	// Browsers may suppress every local candidate. ICE can still learn a
	// peer-reflexive address from authenticated checks sent by that phone.
	if channels != 1 || candidates > 40 {
		return denied
	}
	return nil
}

func create(first instruction) (*webrtc.PeerConnection, error) {
	if first.Op != "offer" || !validSTUN(first.STUN) || (first.Local && first.STUN != "") {
		return nil, denied
	}
	var settings webrtc.SettingEngine
	settings.SetNetworkTypes([]webrtc.NetworkType{webrtc.NetworkTypeUDP4, webrtc.NetworkTypeUDP6})
	settings.SetIncludeLoopbackCandidate(first.Local)
	settings.SetICEMulticastDNSMode(ice.MulticastDNSModeDisabled)
	settings.SetIPFilter(func(ip net.IP) bool {
		if first.Local {
			return ip.IsLoopback()
		}
		return ip.IsGlobalUnicast() && !ip.IsLoopback()
	})
	// Allow time to return to the phone and release the staged hub addresses.
	// Keep retries inside the same signed-invitation ICE session.
	settings.SetICEMaxBindingRequests(50)
	settings.SetICETimeouts(9*time.Second, 30*time.Second, 3*time.Second)
	settings.SetSCTPMaxMessageSize(65536)
	cfg := webrtc.Configuration{}
	if first.STUN != "" {
		cfg.ICEServers = []webrtc.ICEServer{{URLs: []string{first.STUN}}}
	}
	return webrtc.NewAPI(webrtc.WithSettingEngine(settings)).NewPeerConnection(cfg)
}

func run(input io.Reader, output io.Writer) error {
	scanner := bufio.NewScanner(input)
	scanner.Buffer(make([]byte, 16384), maxResult+4096)
	first, err := receive(scanner)
	if err != nil {
		return err
	}
	pc, err := create(first)
	if err != nil {
		return err
	}
	defer pc.Close()
	channel, err := pc.CreateDataChannel(channelLabel, nil)
	if err != nil {
		return err
	}
	var serial sync.Mutex
	enc := json.NewEncoder(output)
	emit := func(m notify) error { serial.Lock(); defer serial.Unlock(); return enc.Encode(m) }
	done := make(chan struct{})
	var stopOnce sync.Once
	stop := func() { stopOnce.Do(func() { close(done) }) }
	pc.OnConnectionStateChange(func(s webrtc.PeerConnectionState) {
		switch s {
		case webrtc.PeerConnectionStateClosed, webrtc.PeerConnectionStateFailed:
			stop()
		}
	})
	pc.OnDataChannel(func(c *webrtc.DataChannel) { _ = c.Close(); stop() })
	var opened atomic.Bool
	ready := make(chan struct{})
	channel.OnOpen(func() {
		pair, e := pc.SCTP().Transport().ICETransport().GetSelectedCandidatePair()
		if e != nil || pair == nil || pair.Local.Typ == webrtc.ICECandidateTypeRelay || pair.Remote.Typ == webrtc.ICECandidateTypeRelay {
			stop()
			return
		}
		if emit(notify{"event": "connected", "local": pair.Local.Typ.String(), "remote": pair.Remote.Typ.String()}) != nil {
			stop()
			return
		}
		opened.Store(true)
		close(ready)
	})
	channel.OnClose(stop)
	channel.OnError(func(error) { stop() })
	channel.OnMessage(func(m webrtc.DataChannelMessage) {
		// Pion starts callbacks independently. A fast answerer can send its
		// first board request before our OnOpen callback has emitted status.
		select {
		case <-ready:
		case <-done:
			return
		case <-time.After(5 * time.Second):
			stop()
			return
		}
		envelope, err := parseRequest(m.Data)
		if !m.IsString || err != nil || emit(notify{"event": "request", "id": envelope.ID, "body": envelope.Body}) != nil {
			stop()
		}
	})
	offer, err := pc.CreateOffer(nil)
	if err != nil {
		return err
	}
	gathering := webrtc.GatheringCompletePromise(pc)
	if err = pc.SetLocalDescription(offer); err != nil {
		return err
	}
	select {
	case <-gathering:
	case <-time.After(14 * time.Second):
		return errors.New("gather_timeout")
	case <-done:
		return denied
	}
	description := pc.LocalDescription()
	if description == nil || !strings.Contains(description.SDP, "a=candidate:") {
		return errors.New("no_candidates")
	}
	if err = emit(notify{"event": "offer", "sdp": description.SDP, "reflexive": strings.Contains(description.SDP, " typ srflx")}); err != nil {
		return err
	}
	pipe := make(chan instruction)
	go func() {
		defer close(pipe)
		for {
			next, err := receive(scanner)
			if err != nil {
				return
			}
			select {
			case pipe <- next:
			case <-done:
				return
			}
		}
	}()
	defer stop()
	expiry := time.NewTimer(200 * time.Second)
	defer expiry.Stop()
	answered := false
	for {
		select {
		case <-done:
			return nil
		case <-expiry.C:
			if !opened.Load() {
				return errors.New("no_direct_path")
			}
		case msg, ok := <-pipe:
			if !ok || msg.Op == "close" {
				return nil
			}
			switch msg.Op {
			case "answer":
				if answered || validateAnswer(msg.SDP, first.Local) != nil {
					return denied
				}
				answered = true
				if err = pc.SetRemoteDescription(webrtc.SessionDescription{Type: webrtc.SDPTypeAnswer, SDP: msg.SDP}); err != nil {
					return err
				}
				expiry.Reset(40 * time.Second)
			case "reply":
				data := []byte(msg.Result)
				if !answered || !opened.Load() || len(data) > maxResult || len(data) == 0 || data[0] != '{' {
					return denied
				}
				start := time.Now()
				for len(data) > 0 {
					for channel.BufferedAmount() > 256*1024 {
						if time.Since(start) > 35*time.Second {
							return errors.New("slow_reader")
						}
						select {
						case <-done:
							return nil
						case <-time.After(10 * time.Millisecond):
						}
					}
					n := min(fragment, len(data))
					if err = channel.Send(data[:n]); err != nil {
						return err
					}
					data = data[n:]
				}
				if err = channel.SendText("."); err != nil {
					return err
				}
			default:
				return denied
			}
		}
	}
}

func main() {
	if len(os.Args) == 2 && os.Args[1] == "--version" {
		fmt.Println("Loomfleet peer protocol 1")
		return
	}
	if len(os.Args) != 1 || run(os.Stdin, os.Stdout) != nil {
		// Do not log peer addresses, session descriptions or raw messages.
		fmt.Fprintln(os.Stderr, "Direct phone connection ended.")
		os.Exit(1)
	}
}
