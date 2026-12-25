package netpath

import (
	"errors"
	"net"
	"sync"
	"syscall"
	"time"
)

// mobileSocket keeps the Pion mux, ICE credentials, DTLS keys and reliable
// channel alive while Android changes the system default route. Rebinding never
// changes the remote destination or creates a listener on a wildcard address.
type mobileSocket struct {
	mu          sync.RWMutex
	current     *net.UDPConn
	advertised  *net.UDPAddr
	network     string
	destination *net.UDPAddr
}

func newMobile(c *net.UDPConn, network string, target *net.UDPAddr) *mobileSocket {
	return &mobileSocket{current: c, advertised: c.LocalAddr().(*net.UDPAddr), network: network, destination: target}
}
func (m *mobileSocket) LocalAddr() net.Addr { return m.advertised }
func (m *mobileSocket) currentConn() *net.UDPConn {
	m.mu.RLock()
	defer m.mu.RUnlock()
	return m.current
}
func (m *mobileSocket) replace(next *net.UDPConn) bool {
	m.mu.Lock()
	prev := m.current
	if prev != nil {
		m.current = next
	}
	m.mu.Unlock()
	if prev == nil {
		if next != nil {
			next.Close()
		}
		return false
	}
	prev.Close()
	return true
}
func (m *mobileSocket) Close() error { m.replace(nil); return nil }
func linkError(err error) bool {
	return errors.Is(err, syscall.ENETDOWN) || errors.Is(err, syscall.ENETUNREACH) ||
		errors.Is(err, syscall.EHOSTUNREACH) || errors.Is(err, syscall.EADDRNOTAVAIL) ||
		errors.Is(err, syscall.ENODEV) || errors.Is(err, syscall.ECONNREFUSED)
}
func (m *mobileSocket) ReadFrom(b []byte) (int, net.Addr, error) {
	for {
		c := m.currentConn()
		if c == nil {
			return 0, nil, net.ErrClosed
		}
		n, addr, err := c.ReadFromUDP(b)
		if m.currentConn() != c {
			continue
		}
		if linkError(err) {
			time.Sleep(80 * time.Millisecond)
			continue
		}
		return n, addr, err
	}
}
func (m *mobileSocket) WriteTo(b []byte, dst net.Addr) (int, error) {
	for {
		c := m.currentConn()
		if c == nil {
			return 0, net.ErrClosed
		}
		n, err := c.WriteTo(b, dst)
		if err != nil && m.currentConn() != c {
			continue
		}
		// UDP loss is recovered by ICE/SCTP, never by replaying a phone action.
		if linkError(err) {
			return len(b), nil
		}
		return n, err
	}
}
func (m *mobileSocket) SetDeadline(t time.Time) error {
	if c := m.currentConn(); c != nil {
		return c.SetDeadline(t)
	}
	return net.ErrClosed
}
func (m *mobileSocket) SetReadDeadline(t time.Time) error {
	if c := m.currentConn(); c != nil {
		return c.SetReadDeadline(t)
	}
	return net.ErrClosed
}
func (m *mobileSocket) SetWriteDeadline(t time.Time) error {
	if c := m.currentConn(); c != nil {
		return c.SetWriteDeadline(t)
	}
	return net.ErrClosed
}

// Rebind is used only after Android reports a new default network. Existing
// routes stay available if a family is temporarily missing on the new network.
func (r Routes) Rebind() bool {
	ok := false
	for _, v := range r {
		if v.mobile == nil {
			continue
		}
		next, err := openRoute(v.mobile.network, v.mobile.destination)
		if err == nil && v.mobile.replace(next) {
			ok = true
		}
	}
	return ok
}
