// Package teststun provides a loopback responder for protocol tests only.
package teststun

import (
	"github.com/pion/stun/v4"
	"net"
	"testing"
)

// A test responder sees the same source port used by the mux. The address
// ranges reserved for documentation never receive traffic in these tests.
func Loop(t *testing.T, network string, respond bool) (*net.UDPAddr, <-chan int) {
	t.Helper()
	bind, public := "127.0.0.1", "192.0.2.11"
	if network == "udp6" {
		bind, public = "::1", "2001:db8::11"
	}
	c, err := net.ListenUDP(network, &net.UDPAddr{IP: net.ParseIP(bind)})
	if err != nil {
		if network == "udp6" {
			t.Skip("IPv6 loopback unavailable")
		}
		t.Fatal(err)
	}
	t.Cleanup(func() { c.Close() })
	ports := make(chan int, 12)
	go func() {
		buf := make([]byte, 4096)
		for {
			n, src, err := c.ReadFromUDP(buf)
			if err != nil {
				return
			}
			msg := new(stun.Message)
			if stun.Decode(buf[:n], msg) != nil || msg.Type != stun.BindingRequest {
				continue
			}
			select {
			case ports <- src.Port:
			default:
			}
			if !respond {
				continue
			}
			// An unrelated transaction cannot set the published port.
			wrong := stun.MustBuild(stun.TransactionID, stun.BindingSuccess, &stun.XORMappedAddress{IP: net.ParseIP(public), Port: 1})
			c.WriteToUDP(wrong.Raw, src)
			good := stun.MustBuild(stun.NewTransactionIDSetter(msg.TransactionID), stun.BindingSuccess, &stun.XORMappedAddress{IP: net.ParseIP(public), Port: src.Port})
			c.WriteToUDP(good.Raw, src)
		}
	}()
	return c.LocalAddr().(*net.UDPAddr), ports
}
