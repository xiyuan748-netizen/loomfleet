package securelink

import (
	"context"
	"crypto/tls"
	"encoding/binary"
	"errors"
	"io"
	"net"
	"regexp"
	"runtime"
	"sync/atomic"
	"syscall"
	"time"

	"golang.org/x/net/websocket"
)

const (
	maxRequest        = 48 << 10
	maxReply          = 8 << 20
	finish     uint32 = ^uint32(0)
	refresh    uint32 = finish - 1
)

type record struct {
	kind uint32
	body []byte
}

type connection struct{ out chan record }
type dialer func(context.Context, string, string) (net.Conn, error)

type Link struct {
	hub       bool
	room, url string
	cfg       *tls.Config
	dial      dialer
	token     atomic.Value
	phone     atomic.Value
	issuer    atomic.Pointer[authorization]
	trusted   atomic.Bool
	revoked   atomic.Bool
	current   atomic.Pointer[connection]
	fresh     atomic.Pointer[resolution]
}

func New(i *Identity, room string, hub bool, route Route) (*Link, error) {
	if !route.Valid(room, hub, time.Now()) {
		return nil, ErrInvalid
	}
	return pinned(i, room, hub, route)
}

var roomName = regexp.MustCompile(`^[0-9a-f]{32}$`)

func pinned(i *Identity, room string, hub bool, route Route) (*Link, error) {
	if !roomName.MatchString(room) || !endpoint.MatchString(route.URL) || len(route.URL) >= 260 {
		return nil, ErrInvalid
	}
	cfg, err := i.config(hub, route.Cert)
	if err != nil {
		return nil, err
	}
	link := &Link{hub: hub, room: room, url: route.URL, cfg: cfg}
	link.dial = link.dialRelay
	link.token.Store(route.Ticket)
	return link, nil
}

// Only the two short-lived, role-bound tickets cross this interface. A
// renewal cannot change the invitation, endpoint or TLS identity.
func (l *Link) Renew(hub, phone string) error {
	if !l.hub || !l.validTicket(hub, true) || !l.validTicket(phone, false) {
		return ErrInvalid
	}
	l.token.Store(hub)
	l.phone.Store(phone)
	if stream := l.current.Load(); stream != nil {
		select {
		case stream.out <- record{refresh, []byte(phone)}:
		default:
			return ErrOffline
		}
	}
	return nil
}

func (l *Link) validTicket(s string, hub bool) bool {
	until := ticketTime(s, l.room, hub)
	now := time.Now().Unix()
	return until > now && until <= now+900
}

// A queue belongs to one connection only. A lost response never makes the
// next connection repeat a user's command.
func (l *Link) Send(body []byte) error {
	maxSize := maxRequest
	if l.hub {
		maxSize = maxReply
	}
	if len(body) == 0 || len(body) > maxSize || body[0] != '{' {
		return ErrInvalid
	}
	stream := l.current.Load()
	if stream == nil {
		return ErrOffline
	}
	select {
	case stream.out <- record{uint32(len(body)), body}:
		return nil
	default:
		return ErrOffline
	}
}

func publicAddress(_, address string, _ syscall.RawConn) error {
	host, _, err := net.SplitHostPort(address)
	ip := net.ParseIP(host)
	if err != nil || !ip.IsGlobalUnicast() || ip.IsPrivate() {
		return ErrInvalid
	}
	return nil
}

// Convert transport errors to a small set of non-sensitive UI states.
// Never propagate WebSocket configuration, headers or connection addresses.
type routeError string

func (e routeError) Error() string { return string(e) }

func networkError(err error) routeError {
	var dial *websocket.DialError
	if errors.As(err, &dial) {
		err = dial.Err
	}
	var dns *net.DNSError
	var cert *tls.CertificateVerificationError
	var proto *websocket.ProtocolError
	switch {
	case errors.As(err, &dns):
		return "relay_dns"
	case errors.Is(err, syscall.EHOSTUNREACH), errors.Is(err, syscall.ENETUNREACH):
		return "relay_route"
	case errors.As(err, &cert):
		return "relay_cert"
	case errors.As(err, &proto):
		return "relay_upgrade"
	default:
		return "relay_dial"
	}
}

// A macOS cached negative A result can outlast a DNS change while AAAA
// remains available on a network without IPv6. Retry via the DNS servers
// already configured on this Mac. Never change DNS settings, destination,
// TLS hostname, or use a hard-coded address or a third-party resolver.
func retryResolution(err error) bool {
	var upgrade *websocket.DialError
	if errors.As(err, &upgrade) {
		err = upgrade.Err
	}
	var dns *net.DNSError
	return errors.As(err, &dns) || errors.Is(err, syscall.EHOSTUNREACH) || errors.Is(err, syscall.ENETUNREACH)
}

func (l *Link) dialRelay(ctx context.Context, url, ticket string) (net.Conn, error) {
	cfg, err := websocket.NewConfig(url, "https://loomfleet-phone.invalid")
	if err != nil {
		return nil, ErrInvalid
	}
	cfg.Header.Set("Authorization", "Bearer "+ticket)
	cfg.Dialer = &net.Dialer{Timeout: 10 * time.Second, Control: publicAddress}
	cfg.TlsConfig = &tls.Config{MinVersion: tls.VersionTLS12, ServerName: cfg.Location.Hostname()}
	ws, err := l.connect(ctx, cfg)
	if runtime.GOOS == "darwin" && err != nil && ctx.Err() == nil && retryResolution(err) {
		cfg.Dialer.Resolver = &net.Resolver{PreferGo: true}
		ws, err = cfg.DialContext(ctx)
	}
	if err != nil {
		return nil, networkError(err)
	}
	ws.PayloadType = websocket.BinaryFrame
	return bounded{ws}, nil
}

type bounded struct{ net.Conn }

func (c bounded) Write(b []byte) (int, error) {
	total := 0
	for len(b) > 0 {
		n, err := c.Conn.Write(b[:min(16384, len(b))])
		total += n
		if err != nil {
			return total, err
		}
		if n == 0 {
			return total, io.ErrShortWrite
		}
		b = b[n:]
	}
	return total, nil
}

func write(c net.Conn, m record) error {
	var header [4]byte
	binary.BigEndian.PutUint32(header[:], m.kind)
	if _, err := c.Write(header[:]); err != nil {
		return err
	}
	if m.kind == refresh {
		if len(m.body) > 160 {
			return ErrInvalid
		}
		if _, err := c.Write([]byte{byte(len(m.body))}); err != nil {
			return err
		}
	}
	if len(m.body) == 0 {
		return nil
	}
	_, err := c.Write(m.body)
	return err
}

// Framing is inside endpoint TLS. Only the local controller can issue new
// routing credentials, and each endpoint bounds data before allocating.
func read(c net.Conn, hub bool) (record, error) {
	var header [4]byte
	if _, err := io.ReadFull(c, header[:]); err != nil {
		return record{}, err
	}
	kind := binary.BigEndian.Uint32(header[:])
	size := kind
	switch kind {
	case finish:
		return record{}, ErrClosed
	case 0:
		return record{}, nil
	case refresh:
		if hub {
			return record{}, ErrInvalid
		}
		if _, err := io.ReadFull(c, header[:1]); err != nil {
			return record{}, err
		}
		size = uint32(header[0])
		if size == 0 || size > 160 {
			return record{}, ErrInvalid
		}
	default:
		if size > maxReply || (hub && size > maxRequest) {
			return record{}, ErrInvalid
		}
	}
	b := make([]byte, size)
	_, err := io.ReadFull(c, b)
	if err == nil && kind != refresh && b[0] != '{' {
		return record{}, ErrInvalid
	}
	return record{kind, b}, err
}

func (l *Link) exchange(ctx context.Context, c net.Conn,
	received func([]byte) error, notify func(string)) error {
	stream := &connection{out: make(chan record, 8)}
	l.current.Store(stream)
	defer l.current.Store(nil)
	done := make(chan struct{})
	defer close(done)
	result := make(chan error, 1)
	records := make(chan []byte)
	go func() {
		for {
			_ = c.SetReadDeadline(time.Now().Add(22 * time.Second))
			m, err := read(c, l.hub)
			if err != nil {
				result <- err
				return
			}
			switch m.kind {
			case 0:
				continue
			case refresh:
				if !l.validTicket(string(m.body), false) {
					result <- ErrInvalid
					return
				}
				l.token.Store(string(m.body))
			default:
				select {
				case records <- m.body:
				case <-done:
					return
				}
			}
		}
	}()
	notify("open")
	if phone, ok := l.phone.Load().(string); ok && l.validTicket(phone, false) {
		_ = c.SetWriteDeadline(time.Now().Add(10 * time.Second))
		if err := write(c, record{refresh, []byte(phone)}); err != nil {
			return err
		}
	}
	pulse := time.NewTicker(7 * time.Second)
	defer pulse.Stop()
	for {
		var next record
		select {
		case <-ctx.Done():
			// A path change is local. Never tell the other endpoint to
			// destroy a valid session just because the default network moved.
			if errors.Is(context.Cause(ctx), ErrOffline) || (l.trusted.Load() && !l.revoked.Load()) {
				return ErrOffline
			}
			_ = c.SetWriteDeadline(time.Now().Add(600 * time.Millisecond))
			if err := write(c, record{kind: finish}); err == nil && l.hub && l.revoked.Load() {
				// Leave time for the phone to read the encrypted revocation and
				// close first. Closing the outer socket immediately can race the
				// relay's final delivery. Local access was already removed.
				select {
				case <-result:
				case <-time.After(1100 * time.Millisecond):
				}
			}
			return ErrClosed
		case err := <-result:
			return err
		case data := <-records:
			if err := received(data); err != nil {
				return ErrInvalid
			}
			continue
		case <-pulse.C:
		case next = <-stream.out:
		}
		_ = c.SetWriteDeadline(time.Now().Add(15 * time.Second))
		if err := write(c, next); err != nil {
			return err
		}
	}
}

func (l *Link) attempt(ctx context.Context, end time.Time,
	received func([]byte) error, notify func(string)) error {
	ticket := l.token.Load().(string)
	if signer := l.issuer.Load(); signer != nil {
		ticket = signer.ticket()
	} else if !l.validTicket(ticket, l.hub) {
		return ErrClosed
	}
	dialCtx, cancel := context.WithDeadline(ctx, minTime(time.Now().Add(11*time.Second), end))
	raw, err := l.dial(dialCtx, l.url, ticket)
	cancel()
	if err != nil {
		var reason routeError
		if errors.As(err, &reason) {
			notify(string(reason))
		}
		return err
	}
	defer func() { _ = raw.SetDeadline(time.Now().Add(250 * time.Millisecond)); _ = raw.Close() }()
	wake := context.AfterFunc(ctx, func() { _ = raw.SetDeadline(time.Now()) })
	defer wake()
	notify("relay_wait")
	wait := 18 * time.Second
	if l.hub && l.trusted.Load() {
		wait = 15 * time.Minute
	}
	_ = raw.SetDeadline(minTime(time.Now().Add(wait), end))
	var b [1]byte
	if _, err = io.ReadFull(raw, b[:]); err != nil {
		return err
	}
	if b[0] != 1 {
		return ErrInvalid
	}
	notify("relay_tls")
	_ = raw.SetDeadline(minTime(time.Now().Add(12*time.Second), end))
	var secure *tls.Conn
	if l.hub {
		secure = tls.Server(raw, l.cfg)
	} else {
		secure = tls.Client(raw, l.cfg)
	}
	if err = secure.HandshakeContext(ctx); err != nil {
		return err
	}
	// The client waits for proof that the server accepted its certificate.
	if l.hub {
		if _, err = secure.Write([]byte{1}); err != nil {
			return err
		}
	} else {
		if _, err = io.ReadFull(secure, b[:]); err != nil {
			return err
		}
		if b[0] != 1 {
			return ErrInvalid
		}
	}
	// Stop the handshake cancellation hook *before* entering exchange.
	// A normal cancellation must leave the authenticated close writable.
	// Only a path change should interrupt blocked I/O immediately.
	if !wake() || ctx.Err() != nil {
		return ErrClosed
	}
	_ = secure.SetDeadline(time.Time{})
	interrupt := context.AfterFunc(ctx, func() {
		if errors.Is(context.Cause(ctx), ErrOffline) {
			_ = raw.SetDeadline(time.Now())
		}
	})
	defer interrupt()
	return l.exchange(ctx, secure, received, notify)
}

// Cancel the whole attempt, including DNS, matchmaking, TLS and blocked
// writes. A stale socket must not hold the next default network hostage.
func (l *Link) onPath(ctx context.Context, end time.Time, rebind <-chan struct{},
	received func([]byte) error, notify func(string)) error {
	if rebind == nil {
		return l.attempt(ctx, end, received, notify)
	}
	path, cancel := context.WithCancelCause(ctx)
	joined := make(chan struct{})
	go func() {
		defer close(joined)
		select {
		case <-path.Done():
		case <-rebind:
			cancel(ErrOffline)
		}
	}()
	err := l.attempt(path, end, received, notify)
	cancel(nil)
	<-joined
	if errors.Is(context.Cause(path), ErrOffline) {
		return ErrOffline
	}
	return err
}

func minTime(a, b time.Time) time.Time {
	if a.Before(b) {
		return a
	}
	return b
}

// Guests have a bounded recovery window. Trusted links remain available
// until the local owner revokes them, the project changes or scope expires.
func (l *Link) Run(ctx context.Context, end time.Time, rebind <-chan struct{},
	received func([]byte) error, state func(string)) error {
	opened := false
	state("relay_dial")
	delay := time.Second
	fastUntil := time.Now().Add(time.Minute)
	for ctx.Err() == nil && (l.trusted.Load() || time.Now().Before(end)) {
		if l.trusted.Load() {
			end = time.Now().Add(time.Hour)
		}
		connected := false
		err := l.onPath(ctx, end, rebind, received, func(stage string) {
			if stage == "open" {
				opened = true
				connected = true
				state(stage)
			} else if !opened || (!l.hub && (stage == "relay_route" || stage == "relay_dial" || stage == "relay_dns")) {
				state(stage)
			}
		})
		if ctx.Err() != nil || (errors.Is(err, ErrClosed) && !(l.hub && l.trusted.Load() && connected)) {
			return ErrClosed
		}
		if errors.Is(err, ErrInvalid) {
			return ErrInvalid
		}
		if connected {
			fastUntil = time.Now().Add(time.Minute)
			end = time.Now().Add(120 * time.Second)
			delay = time.Second
			state("interrupted")
		}
		if errors.Is(err, ErrOffline) {
			fastUntil = time.Now().Add(time.Minute)
			delay = time.Second
			continue
		}
		select {
		case <-ctx.Done():
			return ErrClosed
		case <-time.After(min(delay, time.Until(end))):
		case <-rebind:
			fastUntil = time.Now().Add(time.Minute)
			delay = time.Second
			continue
		}
		maxDelay := 4 * time.Second
		if l.trusted.Load() && !l.hub && time.Now().After(fastUntil) {
			maxDelay = 20 * time.Second
		}
		delay = min(maxDelay, 2*delay)
	}
	return ErrOffline
}
