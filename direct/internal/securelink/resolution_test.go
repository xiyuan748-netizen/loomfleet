package securelink

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"errors"
	"net"
	"net/http"
	"net/http/httptest"
	"slices"
	"testing"
	"time"

	"golang.org/x/net/websocket"
)

func TestAndroidResolutionScope(t *testing.T) {
	hub, phone := endpoints(t)
	answers := []string{"127.0.0.1", "fe80::1", "::ffff:127.0.0.1", "example.net", "10.2.3.4", "2001:db8::1", "192.0.2.1", "192.0.2.2:444"}
	hub.Resolved(answers)
	if hub.fresh.Load() != nil {
		t.Fatal("hub accepted Android answers")
	}
	phone.Resolved(answers)
	if !slices.Equal(phone.fresh.Load().addresses, []string{"192.0.2.1:443", "[2001:db8::1]:443"}) {
		t.Fatal("only numeric, public addresses on 443 can be used")
	}
	phone.Resolved(nil)
	if phone.fresh.Load() != nil {
		t.Fatal("previous path survived rebind")
	}
	phone.Resolved(append(answers, "192.0.2.3"))
	if phone.fresh.Load() != nil {
		t.Fatal("oversized DNS response")
	}
}

func TestRefreshKeepsTLSAndHost(t *testing.T) {
	seen := make(chan bool, 1)
	server := httptest.NewTLSServer(websocket.Handler(func(c *websocket.Conn) {
		r := c.Request()
		seen <- r.Host == "example.com" && r.URL.Path == "/v1" && r.TLS.ServerName == "example.com"
		_ = c.Close()
	}))
	defer server.Close()
	cfg, err := websocket.NewConfig("wss://example.com/v1", "https://loomfleet-phone.invalid")
	if err != nil {
		t.Fatal(err)
	}
	pool := x509.NewCertPool()
	pool.AddCert(server.Certificate())
	cfg.TlsConfig = &tls.Config{ServerName: "example.com", RootCAs: pool, MinVersion: tls.VersionTLS12}
	cfg.Dialer = &net.Dialer{}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	ws, err := upgradeAt(ctx, cfg, server.Listener.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	_ = ws.Close()
	select {
	case ok := <-seen:
		if !ok {
			t.Fatal("changed Host, TLS name or path")
		}
	case <-ctx.Done():
		t.Fatal("no connection")
	}
	cfg.TlsConfig = cfg.TlsConfig.Clone()
	cfg.TlsConfig.ServerName = "mismatch.invalid"
	_, err = upgradeAt(ctx, cfg, server.Listener.Addr().String())
	var invalid *tls.CertificateVerificationError
	if !errors.As(err, &invalid) {
		t.Fatalf("wrong certificate accepted: %T", err)
	}
}

func TestRefreshHonorsCancellation(t *testing.T) {
	started := make(chan struct{})
	srv := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		close(started)
		<-r.Context().Done()
	}))
	defer srv.Close()
	cfg, err := websocket.NewConfig("wss://example.com/v1", "https://loomfleet-phone.invalid")
	if err != nil {
		t.Fatal(err)
	}
	pool := x509.NewCertPool()
	pool.AddCert(srv.Certificate())
	cfg.TlsConfig = &tls.Config{ServerName: "example.com", RootCAs: pool, MinVersion: tls.VersionTLS12}
	cfg.Dialer = &net.Dialer{}
	ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
	defer cancel()
	go func() {
		select {
		case <-started:
			cancel()
		case <-ctx.Done():
		}
	}()
	_, err = upgradeAt(ctx, cfg, srv.Listener.Addr().String())
	if !errors.Is(err, context.Canceled) {
		t.Fatal("a network change must interrupt WebSocket setup")
	}
}
