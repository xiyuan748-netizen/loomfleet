package securelink

import (
	"context"
	"crypto/tls"
	"net"
	"time"

	"golang.org/x/net/websocket"
)

// A fresh Android system answer is scoped to one session on one default
// network. Never persist it or include it in an invitation, log or event.
type resolution struct {
	until     time.Time
	addresses []string
}

func (l *Link) Resolved(answers []string) {
	if l.hub || len(answers) == 0 || len(answers) > 8 {
		l.fresh.Store(nil)
		return
	}
	var v4, v6 []string
	for _, literal := range answers {
		ip := net.ParseIP(literal)
		if ip == nil {
			continue
		}
		address := net.JoinHostPort(ip.String(), "443")
		if publicAddress("tcp", address, nil) != nil {
			continue
		}
		if ip.To4() != nil {
			v4 = append(v4, address)
		} else {
			v6 = append(v6, address)
		}
	}
	l.fresh.Store(&resolution{time.Now().Add(8 * time.Second), append(v4, v6...)})
}

// One retry using DNS replies obtained after a default-resolver failure.
// Only the socket address comes from Android. HTTPS hostname verification,
// Host, path and WebSocket headers always come from the original TLS config.
// The encrypted phone session also authenticates both pinned device keys.
func upgradeAt(ctx context.Context, cfg *websocket.Config, address string) (*websocket.Conn, error) {
	d := tls.Dialer{NetDialer: cfg.Dialer, Config: cfg.TlsConfig}
	conn, err := d.DialContext(ctx, "tcp", address)
	if err != nil {
		return nil, err
	}
	stop := context.AfterFunc(ctx, func() { _ = conn.SetDeadline(time.Now()) })
	ws, err := websocket.NewClient(cfg, conn)
	if !stop() || ctx.Err() != nil {
		_ = conn.Close()
		return nil, ctx.Err()
	}
	if err != nil {
		_ = conn.Close()
		return nil, err
	}
	return ws, nil
}

func (l *Link) connect(ctx context.Context, cfg *websocket.Config) (*websocket.Conn, error) {
	if a := l.fresh.Swap(nil); a != nil && time.Now().Before(a.until) {
		for _, addr := range a.addresses {
			ws, err := upgradeAt(ctx, cfg, addr)
			if err == nil || ctx.Err() != nil || !retryResolution(err) {
				return ws, err
			}
		}
	}
	return cfg.DialContext(ctx)
}
