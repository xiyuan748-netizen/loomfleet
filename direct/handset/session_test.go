package main

import (
	"bytes"
	"context"
	"github.com/xiyuan748-netizen/loomfleet/direct/internal/netpath"
	"github.com/xiyuan748-netizen/loomfleet/direct/internal/teststun"
	"net"
	"strings"
	"testing"
	"time"

	"github.com/pion/ice/v4"
	"github.com/pion/webrtc/v4"
)

const testID = "0123456789abcdef0123456789abcdef"

func fixture(desc string) *invitation {
	return &invitation{Version: 1, Ref: testID, STUN: netpath.Cloudflare, Expires: time.Now().Add(120 * time.Second).Unix(), SDP: desc}
}

func TestRejectUnsafeOffer(t *testing.T) {
	head := "v=0\r\nm=application 9 UDP/DTLS/SCTP webrtc-datachannel\r\n"
	candidate := "a=candidate:0 1 udp 42000 192.0.2.10 45678 typ host\r\n"
	sdp := head + candidate + "a=end-of-candidates\r\n"
	r, why := fixture(sdp).validate(time.Now())
	if why != "" || len(r.candidates) != 1 || r.base != head {
		t.Fatal("candidate was not staged")
	}
	for _, bad := range []string{
		head, sdp + head, strings.Replace(sdp, "udp", "tcp", 1),
		strings.Replace(sdp, "host", "relay", 1), head + strings.Repeat(candidate, 65),
		strings.Replace(sdp, "192.0.2.10", "127.0.0.1", 1),
		strings.Replace(sdp, "192.0.2.10", "169.254.1.3", 1),
		strings.Replace(sdp, "192.0.2.10", "ff02::1", 1),
		strings.Replace(sdp, "192.0.2.10", "host.local", 1),
		strings.Replace(sdp, "192.0.2.10", "0.0.0.0", 1),
	} {
		if _, why := fixture(bad).validate(time.Now()); why == "" {
			t.Fatal("accepted invalid invitation")
		}
	}
	for _, server := range []string{"", "turn:example.test:3478", "stun:example.test:3478", "stun:stun.cloudflare.com:53"} {
		o := fixture(sdp)
		o.STUN = server
		if _, why := o.validate(time.Now()); why != "invalid" {
			t.Fatal("unexpected service accepted")
		}
	}
	if _, why := fixture(sdp).validate(time.Now().Add(180 * time.Second)); why != "expired" {
		t.Fatal("old invitation accepted")
	}
}

func TestLimitedRequests(t *testing.T) {
	for _, op := range []string{"pair", "board", "leave", "start", "columns", "preview", "hold", "cancel"} {
		if !allowed(`{"id":42,"body":{"op":"` + op + `"}}`) {
			t.Fatal(op)
		}
	}
	for _, m := range []string{`{"id":1,"body":{"op":"merge"}}`, `{"id":1,"body":{"op":"settings"}}`, `{"id":0,"body":{"op":"board"}}`, `{}`, strings.Repeat("x", 49153)} {
		if allowed(m) {
			t.Fatal("accepted a non-phone operation")
		}
	}
}

func TestStaleLifecycle(t *testing.T) {
	b := switchboard{resolve: func(ctx context.Context) []*net.UDPAddr { <-ctx.Done(); return nil }}
	if b.handle(command{ID: testID, Action: "probe"}).Kind != "ok" {
		t.Fatal("probe")
	}
	first := b.current
	second := strings.Repeat("a", 32)
	if b.handle(command{ID: second, Action: "probe"}).Kind != "ok" || first.ctx.Err() == nil {
		t.Fatal("did not cancel previous probe")
	}
	if b.handle(command{ID: testID, Action: "close"}).Kind != "error" || b.current == nil {
		t.Fatal("stale close stopped current session")
	}
	if b.handle(command{ID: second, Action: "start"}).Kind != "error" {
		t.Fatal("premature start")
	}
	if b.handle(command{ID: second, Action: "close"}).Kind != "ok" || b.current != nil {
		t.Fatal("close")
	}
}

func waitEvent(t *testing.T, s *session, want string) event {
	t.Helper()
	until := time.Now().Add(7 * time.Second)
	for time.Now().Before(until) {
		e := s.poll()
		if e.Kind == want {
			return e
		}
		if e.Kind != "idle" {
			t.Fatalf("wanted %s got %s %s", want, e.Kind, e.Reason)
		}
		time.Sleep(time.Millisecond * 5)
	}
	t.Fatalf("timed out waiting for %s", want)
	return event{}
}

// The hub initiates ICE against the exact port returned by STUN. The phone
// never releases the staged documentation address. Only loopback is reachable.
func TestHubCanReachMappedPhone(t *testing.T) {
	server, ports := teststun.Loop(t, "udp4", true)
	var settings webrtc.SettingEngine
	var progress netpath.Progress
	if err := progress.Configure(&settings, true); err != nil {
		t.Fatal(err)
	}
	settings.SetICETimeouts(1200*time.Millisecond, 24*time.Second, 420*time.Millisecond)
	settings.SetIncludeLoopbackCandidate(true)
	settings.SetNetworkTypes([]webrtc.NetworkType{webrtc.NetworkTypeUDP4})
	settings.SetIPFilter(func(ip net.IP) bool { return ip.IsLoopback() })
	settings.SetICEMulticastDNSMode(ice.MulticastDNSModeDisabled)
	pc, err := webrtc.NewAPI(webrtc.WithSettingEngine(settings)).NewPeerConnection(webrtc.Configuration{})
	if err != nil {
		t.Fatal(err)
	}
	defer pc.Close()
	progress.Observe(pc)
	dc, err := pc.CreateDataChannel("loomfleet-phone-v1", nil)
	if err != nil {
		t.Fatal(err)
	}
	payload := bytes.Repeat([]byte("任务 🧭"), 49000)
	received := make(chan string, 1)
	dc.OnMessage(func(m webrtc.DataChannelMessage) {
		if !m.IsString {
			return
		}
		received <- string(m.Data)
		if string(m.Data) != `{"id":1,"body":{"op":"board"}}` {
			dc.Send([]byte("back"))
			dc.SendText(".")
			return
		}
		for left := payload; len(left) > 0; {
			n := min(len(left), 12288)
			if err := dc.Send(left[:n]); err != nil {
				return
			}
			left = left[n:]
		}
		dc.SendText(".")
	})
	offer, err := pc.CreateOffer(nil)
	if err != nil {
		t.Fatal(err)
	}
	done := webrtc.GatheringCompletePromise(pc)
	if err = pc.SetLocalDescription(offer); err != nil {
		t.Fatal(err)
	}
	select {
	case <-done:
	case <-time.After(4 * time.Second):
		t.Fatal("gather")
	}
	// Use a documentation address only in the QR. No start is sent.
	o := fixture(strings.ReplaceAll(pc.LocalDescription().SDP, "127.0.0.1", "192.0.2.22"))
	s := newSession(testID)
	defer s.stop("closed")
	go s.run(o, func(context.Context) []*net.UDPAddr { return []*net.UDPAddr{server} })
	e := waitEvent(t, s, "ready")
	if e.Report == nil || e.Report.IPv4 != "mapped" || !strings.Contains(e.SDP, "192.0.2.11") || !strings.Contains(e.SDP, " typ srflx") || strings.Contains(e.SDP, " typ host") {
		t.Fatal("wrong answer")
	}
	// Resolve the test network's synthetic mapping to the listener, retaining its port.
	answer := strings.ReplaceAll(e.SDP, "192.0.2.11", "127.0.0.1")
	if err = pc.SetRemoteDescription(webrtc.SessionDescription{Type: webrtc.SDPTypeAnswer, SDP: answer}); err != nil {
		t.Fatal(err)
	}
	waitEvent(t, s, "open")
	pair, err := pc.SCTP().Transport().ICETransport().GetSelectedCandidatePair()
	if err != nil || pair == nil || pair.Remote.Typ != webrtc.ICECandidateTypeSrflx || int(pair.Remote.Port) != <-ports {
		t.Fatal("connection did not use the STUN socket")
	}
	const request = `{"id":1,"body":{"op":"board"}}`
	s.send <- request
	select {
	case packet := <-received:
		if packet != request {
			t.Fatal("request changed")
		}
	case <-time.After(time.Second * 3):
		t.Fatal("no request")
	}
	var result []byte
	for len(result) < len(payload) {
		result = append(result, waitEvent(t, s, "chunk").Data...)
	}
	waitEvent(t, s, "finish")
	if !bytes.Equal(result, payload) {
		t.Fatal("corrupt reply")
	}
	if progress.Check(pc, true) != "open" {
		t.Fatal("channel not active")
	}
	oldPort := pair.Remote.Port
	s.rebind <- struct{}{}
	stopAt := time.Now().Add(20 * time.Second)
	moved := false
	for time.Now().Before(stopAt) {
		pair, err = pc.SCTP().Transport().ICETransport().GetSelectedCandidatePair()
		if err == nil && pair != nil && pair.Remote.Port != oldPort && progress.Check(pc, true) == "open" {
			moved = true
			break
		}
		time.Sleep(150 * time.Millisecond)
	}
	if !moved {
		t.Fatalf("hub not following verified mobile route, stage %s", progress.Check(pc, true))
	}
	const again = `{"id":2,"body":{"op":"board"}}`
	s.send <- again
	select {
	case got := <-received:
		if got != again {
			t.Fatal("duplicate request after switch")
		}
	case <-time.After(8 * time.Second):
		t.Fatal("request lost during switch")
	}
	for {
		packet := waitNonIdle(t, s)
		if packet.Kind == "progress" {
			continue
		}
		if packet.Kind != "chunk" || string(packet.Data) != "back" {
			t.Fatalf("reply did not return on the new path: %s %s", packet.Kind, packet.Reason)
		}
		break
	}
	if e := waitNonIdle(t, s); e.Kind != "finish" {
		t.Fatal("missing terminator after switch")
	}
	t.Log("same data channel, new source port, verified two-way messages")

}

func waitNonIdle(t *testing.T, s *session) event {
	t.Helper()
	end := time.Now().Add(9 * time.Second)
	for time.Now().Before(end) {
		ev := s.poll()
		if ev.Kind != "idle" {
			return ev
		}
		time.Sleep(25 * time.Millisecond)
	}
	t.Fatal("no channel event after handover")
	return event{}
}
