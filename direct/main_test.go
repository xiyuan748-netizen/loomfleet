package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"io"
	"testing"
	"time"

	"github.com/pion/webrtc/v4"
)

func TestOnlyPhoneMessages(t *testing.T) {
	for _, data := range []string{`{}`, `{"id":1,"body":{"op":"settings"}}`, `{"id":0,"body":{"op":"pair"}}`, `{"id":2,"body":{"op":"merge"}}`, `{"id":3,"body":{"op":"mobile_begin"}}`} {
		if _, err := parseRequest([]byte(data)); err == nil {
			t.Fatal("accepted a non-phone message")
		}
	}
	if _, err := parseRequest([]byte(`{"id":4,"body":{"op":"start"}}`)); err != nil {
		t.Fatal(err)
	}
	for _, s := range []string{"turn:example.test:123", "stun:example.test:123?transport=tcp", "stun:user@example.test:7", "stun:example.test", "https://example.test/", "stun:127.0.0.1:0"} {
		if validSTUN(s) {
			t.Fatal(s)
		}
	}
	for _, s := range []string{"", "stun:example.test:3478", "stun:[fd22::1]:3478"} {
		if !validSTUN(s) {
			t.Fatal(s)
		}
	}
}

func TestDirectOnly(t *testing.T) {
	head := "v=0\r\nm=application 9 UDP/DTLS/SCTP webrtc-datachannel\r\n"
	for _, row := range []string{
		"m=audio 9 UDP/TLS/RTP/SAVPF 111",
		"a=candidate:1 1 udp 20 198.51.100.1 4567 typ relay raddr 10.0.0.2 rport 2345",
		"a=candidate:1 1 udp 20 198.51.100.1 4567 typ prflx",
		"a=candidate:1 1 udp 20 device.local 4567 typ host",
		"a=candidate:1 1 udp 20 169.254.1.2 4567 typ host",
		"a=candidate:1 1 udp 20 fe80::1 4567 typ host",
		"a=candidate:1 1 udp 20 ::1 4567 typ host",
		"a=candidate:1 1 tcp 20 198.51.100.1 4567 typ host tcptype passive",
		"a=candidate:1 1 udp 20 0.0.0.0 0 typ host",
		"a=candidate:1 1 udp 20 127.0.0.1 4888 typ host",
	} {
		if validateAnswer(head+row+"\r\n", false) == nil {
			t.Fatal(row)
		}
	}
	if validateAnswer(head+"a=candidate:1 1 UDP 20 10.0.0.2 8000 typ host\r\n", true) == nil {
		t.Fatal("loopback escaped")
	}
}

func TestLoopback(t *testing.T) {
	in, send := io.Pipe()
	stream, out := io.Pipe()
	defer send.Close()
	defer stream.Close()
	defer in.Close()
	defer out.Close()
	complete := make(chan error, 1)
	go func() { complete <- run(in, out) }()
	lines := make(chan []byte)
	go func() {
		sc := bufio.NewScanner(stream)
		for sc.Scan() {
			lines <- bytes.Clone(sc.Bytes())
		}
	}()
	write := func(x any) {
		t.Helper()
		if err := json.NewEncoder(send).Encode(x); err != nil {
			t.Fatal(err)
		}
	}
	read := func(want string) map[string]any {
		t.Helper()
		var m map[string]any
		select {
		case row := <-lines:
			if json.Unmarshal(row, &m) != nil || m["event"] != want {
				t.Fatalf("expected %s, got %v", want, m["event"])
			}
		case e := <-complete:
			t.Fatalf("unexpected exit: %v", e)
		case <-time.After(10 * time.Second):
			t.Fatal("event timed out", want)
		}
		return m
	}
	local := instruction{Op: "offer", Local: true}
	write(local)
	first := read("offer")
	other, err := create(local)
	if err != nil {
		t.Fatal(err)
	}
	defer other.Close()
	data := make(chan []byte, 1)
	other.OnDataChannel(func(c *webrtc.DataChannel) {
		var seen []byte
		c.OnOpen(func() {
			if err := c.SendText(`{"id":1,"body":{"op":"board"}}`); err != nil {
				t.Error(err)
			}
		})
		c.OnMessage(func(m webrtc.DataChannelMessage) {
			if m.IsString {
				if string(m.Data) != "." {
					t.Error("frame")
				}
				data <- seen
				return
			}
			seen = append(seen, m.Data...)
		})
	})
	if err = other.SetRemoteDescription(webrtc.SessionDescription{Type: webrtc.SDPTypeOffer, SDP: first["sdp"].(string)}); err != nil {
		t.Fatal(err)
	}
	answer, err := other.CreateAnswer(nil)
	if err != nil {
		t.Fatal(err)
	}
	gathered := webrtc.GatheringCompletePromise(other)
	if err = other.SetLocalDescription(answer); err != nil {
		t.Fatal(err)
	}
	select {
	case <-gathered:
	case <-time.After(8 * time.Second):
		t.Fatal("gather")
	}
	write(instruction{Op: "answer", SDP: other.LocalDescription().SDP})
	r := read("connected")
	if r["remote"] == "relay" || r["local"] == "relay" {
		t.Fatal("relay")
	}
	if read("request")["id"].(float64) != 1 {
		t.Fatal("ID not preserved")
	}
	b, _ := json.Marshal(map[string]any{"id": 1, "body": string(bytes.Repeat([]byte("苏州"), 98304))})
	write(instruction{Op: "reply", Result: json.RawMessage(b)})
	select {
	case got := <-data:
		if !bytes.Equal(got, b) {
			t.Fatal("incomplete message")
		}
	case <-time.After(10 * time.Second):
		t.Fatal("missing response")
	}
	write(instruction{Op: "close"})
	select {
	case err = <-complete:
		if err != nil {
			t.Fatal(err)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("shutdown")
	}
}
