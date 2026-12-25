package securelink

import (
	"bytes"
	"context"
	"crypto/tls"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"net"
	"strings"
	"sync"
	"syscall"
	"testing"
	"time"

	"golang.org/x/net/websocket"
)

const room = "12345678123456781234567812345678"
const sample = "wss://loomfleet-testing.example.workers.dev/v1"

func stub(hub bool, duration time.Duration) string {
	role := "phone"
	if hub {
		role = "hub"
	}
	return fmt.Sprintf("lf1.%s.%s.%d.%s", room, role, time.Now().Add(duration).Unix(), strings.Repeat("R", 86))
}

func TestScope(t *testing.T) {
	now := time.Now()
	r := Route{URL: sample, Ticket: stub(false, 10*time.Minute)}
	if !r.Valid(room, false, now) || r.Valid(room, true, now) || r.Valid(room+"a", false, now) ||
		r.Valid(room, false, now.Add(11*time.Minute)) {
		t.Fatal("wrong role, room, or time")
	}
	for _, bad := range []string{"ws://loomfleet-test.me.workers.dev/v1", "wss://user@loomfleet-test.me.workers.dev/v1", sample + "?token=x", sample + "/", sample + "#extra", "wss://127.0.0.1/v1", "wss://not-loomfleet.example.workers.dev/v1", "wss://loomfleet-example.demo.workers.dev.example.com/v1"} {
		r.URL = bad
		if r.Valid(room, false, now) {
			t.Fatal(bad)
		}
	}
	for _, addr := range []string{"localhost:443", "[::1]:443", "10.0.0.5:443", "[::ffff:127.0.0.1]:443", "[fe80::1]:443", "192.168.0.1:443", "0.0.0.0:443"} {
		if publicAddress("tcp", addr, nil) == nil {
			t.Fatal(addr)
		}
	}
}

func endpoints(t *testing.T) (*Link, *Link) {
	t.Helper()
	a, err := NewIdentity(true)
	if err != nil {
		t.Fatal(err)
	}
	b, err := NewIdentity(false)
	if err != nil {
		t.Fatal(err)
	}
	hub, err := New(a, room, true, Route{sample, stub(true, 8*time.Minute), b.Public()})
	if err != nil {
		t.Fatal(err)
	}
	phone, err := New(b, room, false, Route{sample, stub(false, 8*time.Minute), a.Public()})
	if err != nil {
		t.Fatal(err)
	}
	return hub, phone
}

func TestMutualTLS(t *testing.T) {
	for _, bad := range []string{"", "hub", "phone"} {
		t.Run("mismatch_"+bad, func(t *testing.T) {
			a, b := endpoints(t)
			c, d := endpoints(t)
			if bad == "phone" {
				b = d
			}
			if bad == "hub" {
				a = c
			}
			if a.cfg.ClientAuth != tls.RequireAndVerifyClientCert || b.cfg.InsecureSkipVerify {
				t.Fatal("unverified")
			}
			s, f := net.Pipe()
			defer s.Close()
			defer f.Close()
			sx := tls.Server(s, a.cfg)
			cx := tls.Client(f, b.cfg)
			_ = s.SetDeadline(time.Now().Add(2 * time.Second))
			_ = f.SetDeadline(time.Now().Add(2 * time.Second))
			result := make(chan error, 1)
			go func() { result <- sx.Handshake(); s.Close() }()
			err := cx.Handshake()
			serr := <-result
			if bad == "" && (err != nil || serr != nil) {
				t.Fatalf("peer cert: %v %v", serr, err)
			}
			if bad != "" && serr == nil {
				t.Fatal("accepted another identity")
			}
			if bad == "" && cx.ConnectionState().Version != tls.VersionTLS13 {
				t.Fatal("downgrade")
			}
		})
	}
}

func TestBoundedRecords(t *testing.T) {
	for _, length := range []uint32{refresh, maxRequest + 1, maxReply + 1, 1 << 31} {
		a, b := net.Pipe()
		go func() { _ = binary.Write(a, binary.BigEndian, length); a.Close() }()
		if _, err := read(b, true); !errors.Is(err, ErrInvalid) {
			t.Fatal(length, err)
		}
		b.Close()
	}
	a, b := net.Pipe()
	go func() { write(a, record{kind: 4, body: []byte("1234")}); a.Close() }()
	if _, err := read(b, true); !errors.Is(err, ErrInvalid) {
		t.Fatal("accepted non-JSON")
	}
	b.Close()
}

// The Worker sends its ready byte before it forwards either peer's TLS
// bytes. Two independent writers on net.Pipe would race the ClientHello.
type pairedConn struct {
	net.Conn
	ready bool
}

func (p *pairedConn) Read(buf []byte) (int, error) {
	if !p.ready && len(buf) > 0 {
		p.ready = true
		buf[0] = 1
		return 1, nil
	}
	return p.Conn.Read(buf)
}

func joinedPipe() (net.Conn, net.Conn) {
	a, b := net.Pipe()
	return &pairedConn{Conn: a}, &pairedConn{Conn: b}
}

type tapped struct {
	net.Conn
	observed *bytes.Buffer
}

func (c tapped) Write(b []byte) (int, error) {
	c.observed.Write(b)
	return c.Conn.Write(b)
}

func TestRecovery(t *testing.T) {
	hub, phone := endpoints(t)
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	revert := make(chan struct{}, 1)
	h, f := make(chan net.Conn, 1), make(chan net.Conn, 1)
	var tapes []*bytes.Buffer
	join := func() {
		server, client := joinedPipe()
		var s, c bytes.Buffer
		tapes = append(tapes, &s, &c)
		h <- tapped{server, &s}
		f <- tapped{client, &c}
	}
	dialerFor := func(ch chan net.Conn) dialer {
		return func(ctx context.Context, url, token string) (net.Conn, error) {
			select {
			case c := <-ch:
				return c, nil
			case <-ctx.Done():
				return nil, ctx.Err()
			}
		}
	}
	hub.dial = dialerFor(h)
	phone.dial = dialerFor(f)
	updates := make(chan string, 24)
	recv := make(chan string, 4)
	log := func(v string) {
		if v == "open" || v == "interrupted" {
			updates <- v
		}
	}
	receive := func(b []byte) error { recv <- string(b); return nil }
	join()
	done := make(chan error, 2)
	end := time.Now().Add(8 * time.Second)
	var wg sync.WaitGroup
	wg.Add(2)
	go func() { defer wg.Done(); done <- hub.Run(ctx, end, nil, receive, log) }()
	go func() { defer wg.Done(); done <- phone.Run(ctx, end, revert, receive, log) }()
	wait := func(ch chan string, value string) {
		t.Helper()
		select {
		case got := <-ch:
			if got != value {
				t.Fatalf("unexpected data or state: len=%d", len(got))
			}
		case err := <-done:
			t.Fatalf("early exit %v", err)
		case <-time.After(6 * time.Second):
			t.Fatalf("missing event (size=%d)", len(value))
		}
	}
	wait(updates, "open")
	wait(updates, "open")
	payload := `{"id":1,"body":{"op":"board","detail":"private marker"}}`
	if err := phone.Send([]byte(payload)); err != nil {
		t.Fatal(err)
	}
	wait(recv, payload)
	ticket := stub(false, 9*time.Minute)
	if hub.Renew(stub(true, 9*time.Minute), ticket) != nil {
		t.Fatal("refresh")
	}
	large := `{"id":1,"body":"` + strings.Repeat("private marker", 96000) + `"}`
	if hub.Send([]byte(large)) != nil {
		t.Fatal("reply")
	}
	wait(recv, large)
	if phone.token.Load() != ticket {
		t.Fatal("renewal missing")
	}
	revert <- struct{}{}
	wait(updates, "interrupted")
	wait(updates, "interrupted")
	if !errors.Is(phone.Send([]byte(`{"id":2,"body":{"op":"start"}}`)), ErrOffline) {
		t.Fatal("offline queue")
	}
	join()
	wait(updates, "open")
	wait(updates, "open")
	if phone.Send([]byte(payload)) != nil {
		t.Fatal("retry")
	}
	wait(recv, payload)
	cancel()
	wg.Wait()
	for _, tape := range tapes {
		if bytes.Contains(tape.Bytes(), []byte("private marker")) || bytes.Contains(tape.Bytes(), []byte(ticket)) {
			t.Fatal("plaintext leaked to relay")
		}
	}
	if !errors.Is(<-done, ErrClosed) || !errors.Is(<-done, ErrClosed) {
		t.Fatal("close")
	}
	if len(recv) != 0 {
		t.Fatal("duplicate")
	}
}

func TestUnreadableRefresh(t *testing.T) {
	a, b := net.Pipe()
	defer b.Close()
	go func() { defer a.Close(); _ = binary.Write(a, binary.BigEndian, refresh); _, _ = a.Write([]byte{88}) }()
	if _, err := read(b, false); !errors.Is(err, io.EOF) {
		t.Fatal(err)
	}
}

func TestNetworkErrorsAreRedacted(t *testing.T) {
	for _, v := range []struct {
		cause error
		want  routeError
	}{
		{&net.OpError{Op: "dial", Err: &net.DNSError{Name: "private.invalid", Err: "unknown"}}, "relay_dns"},
		{&tls.CertificateVerificationError{Err: errors.New("private.invalid")}, "relay_cert"},
		{websocket.ErrBadStatus, "relay_upgrade"},
		{&net.OpError{Op: "dial", Err: syscall.EHOSTUNREACH}, "relay_route"},
		{syscall.ENETUNREACH, "relay_route"},
		{errors.New("private.invalid"), "relay_dial"},
	} {
		wrapped := &websocket.DialError{Err: v.cause}
		if got := networkError(wrapped); got != v.want || strings.Contains(got.Error(), "private") {
			t.Fatal("unsafe network state")
		}
	}
}
