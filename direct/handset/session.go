// A single invitation-scoped, ordered data channel. All work which may
// block runs outside WebView's JavaScript interface.
package main

import (
	"context"
	"encoding/hex"
	"encoding/json"
	"errors"
	"github.com/xiyuan748-netizen/loomfleet/direct/internal/netpath"
	"github.com/xiyuan748-netizen/loomfleet/direct/internal/securelink"
	"net"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/pion/ice/v4"
	"github.com/pion/transport/v5/stdnet"
	"github.com/pion/webrtc/v4"
)

type invitation struct {
	Remember bool              `json:"remember,omitempty"`
	Relay    *securelink.Route `json:"relay,omitempty"`
	Version  int               `json:"v"`
	Ref      string            `json:"ref"`
	SDP      string            `json:"sdp"`
	Expires  int64             `json:"expires"`
	STUN     string            `json:"stun"`
	Local    bool              `json:"local"`
}
type command struct {
	Resolved []string           `json:"resolved,omitempty"`
	Device   *securelink.Device `json:"device,omitempty"`
	Action   string             `json:"action"`
	ID       string             `json:"id"`
	Offer    *invitation        `json:"offer"`
	Packet   string             `json:"packet"`
}
type event struct {
	Device *securelink.Device `json:"device,omitempty"`
	Public string             `json:"public,omitempty"`
	Cert   string             `json:"cert,omitempty"`
	Kind   string             `json:"kind"`
	Reason string             `json:"reason,omitempty"`
	Report *netpath.Report    `json:"report,omitempty"`
	SDP    string             `json:"sdp,omitempty"`
	Data   []byte             `json:"data,omitempty"`
}

type remote struct {
	base       string
	candidates []string
	addrs      []*net.UDPAddr
}

func identifier(v string) bool {
	if len(v) != 32 || strings.ToLower(v) != v {
		return false
	}
	_, err := hex.DecodeString(v)
	return err == nil
}

// Parse again at the native boundary. No mDNS, multicast, link-local,
// loopback, TCP, media or TURN. Do not send checks while returning the QR.
func (o *invitation) validate(now time.Time) (*remote, string) {
	if o == nil || o.Version != 1 || !identifier(o.Ref) || o.STUN != netpath.Cloudflare || o.Local || len(o.SDP) > 24576 ||
		!strings.HasPrefix(o.SDP, "v=0\r\n") || strings.ContainsAny(o.SDP, "\x00") {
		return nil, "invalid"
	}
	if o.Expires <= now.Unix() || o.Expires > now.Unix()+300 {
		return nil, "expired"
	}
	r := &remote{}
	var base []string
	media := 0
	for _, line := range strings.Split(o.SDP, "\r\n") {
		if strings.ContainsAny(line, "\r\n") {
			return nil, "invalid"
		}
		switch {
		case strings.HasPrefix(line, "m="):
			fields := strings.Fields(line)
			if len(fields) != 4 || fields[0] != "m=application" || fields[2] != "UDP/DTLS/SCTP" || fields[3] != "webrtc-datachannel" {
				return nil, "invalid"
			}
			media++
		case strings.HasPrefix(line, "a=candidate:"):
			c, err := ice.UnmarshalCandidate(strings.TrimPrefix(line, "a=candidate:"))
			if err != nil || !c.NetworkType().IsUDP() || (c.Type() != ice.CandidateTypeHost && c.Type() != ice.CandidateTypeServerReflexive) ||
				(c.Component() != 1 && c.Component() != 2) || c.Port() < 1 || c.Port() > 65535 || len(r.candidates) >= 64 {
				return nil, "invalid"
			}
			ip := net.ParseIP(c.Address())
			if !netpath.Usable(ip) {
				return nil, "invalid"
			}
			r.candidates = append(r.candidates, line[2:])
			r.addrs = append(r.addrs, &net.UDPAddr{IP: ip, Port: c.Port()})
			continue
		case line == "a=end-of-candidates":
			continue
		case strings.HasPrefix(strings.ToLower(strings.TrimSpace(line)), "a=candidate"):
			return nil, "invalid"
		}
		base = append(base, line)
	}
	if media != 1 || len(r.candidates) == 0 {
		return nil, "candidates"
	}
	r.base = strings.Join(base, "\r\n")
	return r, ""
}

func allowed(packet string) bool {
	var req struct {
		ID   uint64 `json:"id"`
		Body struct {
			Op string `json:"op"`
		} `json:"body"`
	}
	if len(packet) > 49152 || json.Unmarshal([]byte(packet), &req) != nil || req.ID == 0 {
		return false
	}
	switch req.Body.Op {
	case "board", "pair", "leave", "start", "columns", "preview", "hold", "cancel":
		return true
	}
	return false
}

type session struct {
	relay      atomic.Pointer[securelink.Link]
	id         string
	ctx        context.Context
	cancel     context.CancelCauseFunc
	stream     chan event
	start      chan struct{}
	rebind     chan struct{}
	send       chan string
	joined     chan *webrtc.DataChannel
	up         atomic.Bool
	staged     atomic.Bool
	hasChannel atomic.Bool
}

func newSession(id string) *session {
	ctx, cancel := context.WithCancelCause(context.Background())
	return &session{id: id, ctx: ctx, cancel: cancel, stream: make(chan event, 32), start: make(chan struct{}, 1), rebind: make(chan struct{}, 1), send: make(chan string, 8), joined: make(chan *webrtc.DataChannel, 1)}
}
func (s *session) stop(reason string) { s.cancel(errors.New(reason)) }
func (s *session) emit(e event) {
	select {
	case <-s.ctx.Done():
	case s.stream <- e:
	case <-time.After(12 * time.Second):
		s.stop("offline")
	}
}
func (s *session) poll() event {
	// Drain the last packet before reporting the peer's close.
	select {
	case e := <-s.stream:
		return e
	default:
	}
	if cause := context.Cause(s.ctx); cause != nil {
		return event{Kind: "error", Reason: cause.Error()}
	}
	return event{Kind: "idle"}
}

func (s *session) attach(dc *webrtc.DataChannel) {
	if dc.Label() != "loomfleet-phone-v1" || !dc.Ordered() || dc.MaxPacketLifeTime() != nil || dc.MaxRetransmits() != nil || !s.hasChannel.CompareAndSwap(false, true) {
		s.stop("invalid")
		return
	}
	dc.OnClose(func() { s.stop("revoked") })
	dc.OnError(func(error) { s.stop("offline") })
	dc.OnOpen(func() {
		select {
		case s.joined <- dc:
		case <-s.ctx.Done():
		}
	})
	var count, pieces int
	dc.OnMessage(func(msg webrtc.DataChannelMessage) {
		if msg.IsString {
			if string(msg.Data) != "." || count == 0 {
				s.stop("invalid")
				return
			}
			count, pieces = 0, 0
			s.emit(event{Kind: "finish"})
			return
		}
		count += len(msg.Data)
		pieces++
		if len(msg.Data) == 0 || len(msg.Data) > 16384 || count > 8<<20 || pieces > 1024 {
			s.stop("invalid")
			return
		}
		s.emit(event{Kind: "chunk", Data: append([]byte(nil), msg.Data...)})
	})
}

func (s *session) run(o *invitation, resolve netpath.Resolver) {
	if o != nil && o.Relay != nil {
		s.runRelay(o)
		return
	}
	var r *remote
	if o != nil {
		var reason string
		r, reason = o.validate(time.Now())
		if reason != "" {
			s.stop(reason)
			return
		}
	} else {
		r = &remote{}
	}
	paths := netpath.Discover(s.ctx, resolve, r.addrs, 6*time.Second)
	defer paths.Close()
	if s.ctx.Err() != nil {
		return
	}
	summary := paths.Report()
	if o == nil {
		s.emit(event{Kind: "tested", Report: &summary})
		s.stop("closed")
		return
	}
	if time.Now().Unix() >= o.Expires {
		s.stop("expired")
		return
	}
	mux := paths.Transport()
	if mux == nil {
		s.emit(event{Kind: "error", Reason: "route", Report: &summary})
		s.stop("route")
		return
	}
	var settings webrtc.SettingEngine
	settings.LoggerFactory = netpath.QuietLogger()
	settings.SetNet(&stdnet.Net{})
	settings.SetNetworkTypes([]webrtc.NetworkType{webrtc.NetworkTypeUDP4, webrtc.NetworkTypeUDP6})
	settings.SetICEMulticastDNSMode(ice.MulticastDNSModeDisabled)
	settings.SetICEUDPMux(mux)
	settings.SetICEMaxBindingRequests(50)
	settings.SetICETimeouts(7*time.Second, 305*time.Second, 2*time.Second)
	var progress netpath.Progress
	if err := progress.Configure(&settings, false); err != nil {
		s.stop("engine")
		return
	}
	settings.SetSCTPMaxMessageSize(65536)
	pc, err := webrtc.NewAPI(webrtc.WithSettingEngine(settings)).NewPeerConnection(webrtc.Configuration{})
	if err != nil {
		s.stop("engine")
		return
	}
	defer pc.Close()
	progress.Observe(pc)
	pc.OnDataChannel(s.attach)
	pc.OnConnectionStateChange(func(state webrtc.PeerConnectionState) {
		switch state {
		case webrtc.PeerConnectionStateFailed, webrtc.PeerConnectionStateClosed:
			if s.up.Load() {
				s.stop("offline")
			} else {
				s.stop("timeout")
			}
		}
	})
	if err = pc.SetRemoteDescription(webrtc.SessionDescription{Type: webrtc.SDPTypeOffer, SDP: r.base}); err != nil {
		s.stop("invalid")
		return
	}
	done := webrtc.GatheringCompletePromise(pc)
	answer, err := pc.CreateAnswer(nil)
	if err != nil || pc.SetLocalDescription(answer) != nil {
		s.stop("engine")
		return
	}
	select {
	case <-done:
	case <-s.ctx.Done():
		return
	case <-time.After(3 * time.Second):
		s.stop("engine")
		return
	}
	local := pc.LocalDescription()
	if local == nil {
		s.stop("engine")
		return
	}
	encoded, err := paths.Signal(local.SDP, false)
	if err != nil || len(encoded) > 24576 {
		s.stop("engine")
		return
	}
	s.staged.Store(true)
	s.emit(event{Kind: "ready", Report: &summary, SDP: encoded})
	keep, stop := context.WithCancel(s.ctx)
	defer stop()
	go paths.Maintain(keep, func() {
		if !s.up.Load() {
			s.stop("changed")
		}
	})
	deadline := time.NewTimer(time.Until(time.Unix(o.Expires, 0)))
	defer deadline.Stop()
	var channel *webrtc.DataChannel
	var checking <-chan time.Time
	started := false
	ticker := time.NewTicker(500 * time.Millisecond)
	defer ticker.Stop()
	last := ""
	var interrupted time.Time
	var retry <-chan time.Time
	for {
		select {
		case <-s.ctx.Done():
			return
		case <-deadline.C:
			if channel == nil {
				s.stop("expired")
				return
			}
		case <-s.rebind:
			if channel != nil {
				if !paths.Rebind() {
					retry = time.After(1500 * time.Millisecond)
				} else {
					retry = nil
				}
			}
		case <-retry:
			retry = nil
			if channel != nil && !paths.Rebind() {
				retry = time.After(2500 * time.Millisecond)
			}
		case <-ticker.C:
			if !started && channel == nil {
				continue
			}
			stage := progress.Check(pc, channel != nil)
			if stage == "interrupted" {
				if interrupted.IsZero() {
					interrupted = time.Now()
				}
				if time.Since(interrupted) >= 120*time.Second {
					s.stop("offline")
					return
				}
			} else {
				interrupted = time.Time{}
			}
			if stage != last {
				resumed := last == "interrupted"
				last = stage
				if stage != "open" || resumed {
					s.emit(event{Kind: "progress", Reason: stage})
				}
			}
		case <-checking:
			s.stop("timeout")
			return
		case <-s.start:
			if started || channel != nil {
				continue
			}
			started = true
			accepted := 0
			for _, candidate := range r.candidates {
				if pc.AddICECandidate(webrtc.ICECandidateInit{Candidate: candidate}) == nil {
					accepted++
				}
			}
			if accepted == 0 {
				s.stop("candidates")
				return
			}
			checking = time.After(40 * time.Second)
		case c := <-s.joined:
			pair, err := pc.SCTP().Transport().ICETransport().GetSelectedCandidatePair()
			if err != nil || pair == nil || pair.Local == nil || pair.Remote == nil || pair.Local.Typ == webrtc.ICECandidateTypeRelay || pair.Remote.Typ == webrtc.ICECandidateTypeRelay {
				s.stop("invalid")
				return
			}
			channel = c
			s.up.Store(true)
			stop()
			checking = nil
			deadline.Stop()
			s.emit(event{Kind: "open"})
		case packet := <-s.send:
			if channel == nil || channel.SendText(packet) != nil {
				s.stop("offline")
				return
			}
		}
	}
}

type switchboard struct {
	sync.Mutex
	current *session
	resolve netpath.Resolver
}

func (b *switchboard) handle(c command) event {
	b.Lock()
	defer b.Unlock()
	invalid := event{Kind: "error", Reason: "invalid"}
	ok := event{Kind: "ok"}
	if !identifier(c.ID) {
		return invalid
	}
	s := b.current
	switch c.Action {
	case "resume":
		if c.Device == nil || c.Offer != nil || c.Packet != "" {
			return invalid
		}
		if s != nil {
			s.stop("closed")
		}
		s = newSession(c.ID)
		b.current = s
		go s.resume(c.Device)
		return ok
	case "probe", "begin":
		if (c.Action == "probe") != (c.Offer == nil) {
			return invalid
		}
		if s != nil {
			s.stop("closed")
		}
		s = newSession(c.ID)
		b.current = s
		go s.run(c.Offer, b.resolve)
		return ok
	}
	if s == nil || s.id != c.ID {
		return event{Kind: "error", Reason: "closed"}
	}
	switch c.Action {
	case "poll":
		if link := s.relay.Load(); link != nil && len(c.Resolved) != 0 {
			link.Resolved(c.Resolved)
		}
		return s.poll()
	case "close":
		s.stop("closed")
		b.current = nil
		return ok
	case "start":
		if !s.staged.Load() {
			return invalid
		}
		select {
		case s.start <- struct{}{}:
		default:
		}
		return ok
	case "rebind":
		if link := s.relay.Load(); link != nil {
			link.Resolved(nil)
		} else if !s.up.Load() {
			return invalid
		}
		select {
		case s.rebind <- struct{}{}:
		default:
		}
		return ok
	case "send":
		if !s.up.Load() || !allowed(c.Packet) {
			return invalid
		}
		if link := s.relay.Load(); link != nil {
			if link.Send([]byte(c.Packet)) != nil {
				return event{Kind: "error", Reason: "offline"}
			}
			return ok
		}
		select {
		case s.send <- c.Packet:
			return ok
		default:
			return event{Kind: "error", Reason: "busy"}
		}
	}
	return invalid
}

var phone = switchboard{resolve: netpath.SystemSTUN}

func dispatch(input []byte) string {
	var c command
	if len(input) == 0 || len(input) > 110592 || json.Unmarshal(input, &c) != nil {
		return `{"kind":"error","reason":"invalid"}`
	}
	data, err := json.Marshal(phone.handle(c))
	if err != nil {
		return `{"kind":"error","reason":"invalid"}`
	}
	return string(data)
}

func main() {}
