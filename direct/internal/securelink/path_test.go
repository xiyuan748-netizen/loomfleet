package securelink

import (
	"context"
	"crypto/tls"
	"golang.org/x/net/websocket"
	"net"
	"syscall"
	"testing"
	"time"
)

// Rebinding must cancel work before the TLS stream is open, too.
func TestMoveBeforeOpen(t *testing.T) {
	for _, step := range []string{"dns", "wait", "tls"} {
		t.Run(step, func(t *testing.T) {
			_, phone := endpoints(t)
			ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
			defer cancel()
			changed := make(chan struct{}, 1)
			retry := make(chan struct{})
			var calls int
			phone.dial = func(ctx context.Context, _, _ string) (net.Conn, error) {
				calls++
				if calls > 1 {
					if calls == 2 {
						close(retry)
					}
					<-ctx.Done()
					return nil, ctx.Err()
				}
				if step == "dns" {
					changed <- struct{}{}
					<-ctx.Done()
					return nil, ctx.Err()
				}
				a, b := net.Pipe()
				t.Cleanup(func() { b.Close() })
				if step == "tls" {
					go func() { _, _ = b.Write([]byte{1}) }()
				}
				return a, nil
			}
			done := make(chan struct{})
			go func() {
				defer close(done)
				phone.Run(ctx, time.Now().Add(20*time.Second), changed, func([]byte) error { return nil }, func(stage string) {
					if stage == "relay_"+step {
						changed <- struct{}{}
					}
				})
			}()
			select {
			case <-retry:
			case <-time.After(1500 * time.Millisecond):
				t.Error("network change held up by previous socket")
			}
			cancel()
			<-done
		})
	}
}

func TestOnlyResolverOrRoutingErrorsRequery(t *testing.T) {
	for _, tc := range []struct {
		e     error
		retry bool
	}{
		{&net.DNSError{IsNotFound: true}, true},
		{&net.OpError{Op: "dial", Err: syscall.EHOSTUNREACH}, true},
		{syscall.ENETUNREACH, true},
		{syscall.ECONNREFUSED, false},
		{context.Canceled, false},
		{websocket.ErrBadStatus, false},
		{&tls.CertificateVerificationError{}, false},
		{ErrInvalid, false},
	} {
		if retryResolution(&websocket.DialError{Err: tc.e}) != tc.retry {
			t.Fatalf("wrong policy %T", tc.e)
		}
	}
}
