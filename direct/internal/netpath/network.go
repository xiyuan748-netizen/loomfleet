// Package netpath binds the OS-selected route for each address family. Discovery and ICE must share each UDP socket.
package netpath

import (
	"context"
	"errors"
	"io"
	"net"
	"strings"
	"sync"
	"time"

	"github.com/pion/ice/v4"
	"github.com/pion/logging"
	"github.com/pion/transport/v5/stdnet"
)

const Cloudflare = "stun:stun.cloudflare.com:3478"

type Resolver func(context.Context) []*net.UDPAddr

// Use the system resolver, including Android Private DNS and network selection.
// Invitations cannot supply hostnames, arbitrary ports, relays, or credentials here.
func SystemSTUN(ctx context.Context) []*net.UDPAddr {
	ctx, cancel := context.WithTimeout(ctx, 4*time.Second)
	defer cancel()
	rows, err := net.DefaultResolver.LookupIPAddr(ctx, "stun.cloudflare.com")
	if err != nil {
		return nil
	}
	var result []*net.UDPAddr
	for _, row := range rows {
		if Usable(row.IP) && !row.IP.IsPrivate() {
			result = append(result, &net.UDPAddr{IP: row.IP, Port: 3478})
		}
	}
	return result
}

func Usable(ip net.IP) bool { return ip.IsGlobalUnicast() && !ip.IsLoopback() }
func family(ip net.IP) string {
	if ip.To4() != nil {
		return "udp4"
	}
	return "udp6"
}

type route struct {
	status                string
	mobile                *mobileSocket
	mux                   *ice.UniversalUDPMuxDefault
	server, mapped, local *net.UDPAddr
}
type Routes [2]route

// Only non-sensitive outcomes cross the diagnostics interface. Addresses appear
// solely in the short-lived invitation response going back to the user's hub.
type Report struct {
	DNS  bool   `json:"dns"`
	IPv4 string `json:"v4"`
	IPv6 string `json:"v6"`
}

func (r Routes) Report() Report {
	return Report{DNS: r[0].server != nil || r[1].server != nil, IPv4: r[0].status, IPv6: r[1].status}
}

func QuietLogger() *logging.DefaultLoggerFactory {
	f := logging.NewDefaultLoggerFactory()
	f.DefaultLogLevel = logging.LogLevelDisabled
	f.Writer = io.Discard
	return f
}

// A datagram connect selects the source address without sending a packet.
// Bind that address on a new unconnected socket before any STUN request.
func openRoute(network string, target *net.UDPAddr) (*net.UDPConn, error) {
	c, err := net.DialUDP(network, nil, target)
	if err != nil {
		return nil, err
	}
	local := c.LocalAddr().(*net.UDPAddr)
	c.Close()
	return net.ListenUDP(network, &net.UDPAddr{IP: local.IP, Zone: local.Zone})
}

func (r *route) discover(ctx context.Context, network string, endpoints, hubs []*net.UDPAddr, wait time.Duration) {
	r.status = "no-dns"
	var options []*net.UDPAddr
	for _, s := range endpoints {
		if family(s.IP) == network && len(options) < 2 {
			options = append(options, s)
		}
	}
	var target *net.UDPAddr
	if len(options) > 0 {
		r.server = options[0]
		target = r.server
	} else {
		// A failed lookup should not discard peer-reflexive ICE or a local route.
		for _, addr := range hubs {
			if family(addr.IP) == network {
				target = addr
				break
			}
		}
	}
	if target == nil || ctx.Err() != nil {
		return
	}
	c, err := openRoute(network, target)
	if err != nil {
		r.status = "no-route"
		return
	}
	r.local = c.LocalAddr().(*net.UDPAddr)
	var endpoint net.PacketConn = c
	if len(hubs) > 0 {
		r.mobile = newMobile(c, network, target)
		endpoint = r.mobile
	}
	r.mux = ice.NewUniversalUDPMuxDefault(ice.UniversalUDPMuxParams{
		UDPConn: endpoint, Net: &stdnet.Net{}, Logger: QuietLogger().NewLogger("ice"),
		XORMappedAddrCacheTTL: 5 * time.Second,
	})
	if len(options) == 0 {
		return
	}
	r.status = "no-reply"
	for _, s := range options {
		if ctx.Err() != nil {
			return
		}
		m, e := r.mux.GetXORMappedAddrContext(ctx, s, wait/time.Duration(len(options)))
		if e != nil || m == nil || m.Port < 1 || m.Port > 65535 || !Usable(m.IP) || family(m.IP) != network {
			continue
		}
		r.server = s
		r.mapped = &net.UDPAddr{IP: m.IP, Port: m.Port}
		r.status = "mapped"
		return
	}
}

func Discover(ctx context.Context, resolve Resolver, hubs []*net.UDPAddr, wait time.Duration) Routes {
	endpoints := resolve(ctx)
	var all Routes
	var wg sync.WaitGroup
	for i, network := range []string{"udp4", "udp6"} {
		wg.Add(1)
		go func() {
			defer wg.Done()
			all[i].discover(ctx, network, endpoints, hubs, wait)
		}()
	}
	wg.Wait()
	return all
}
func (r Routes) Close() {
	for _, v := range r {
		if v.mux != nil {
			v.mux.Close()
		}
	}
}
func (r Routes) Transport() ice.UDPMux {
	var list []ice.UDPMux
	for _, v := range r {
		if v.mux != nil {
			list = append(list, v.mux)
		}
	}
	if len(list) == 0 {
		return nil
	}
	return ice.NewMultiUDPMuxDefault(list...)
}

// Retain the mapping only while the QR is being returned. An ICE channel
// owns its own keepalives. Stop immediately on connect or cancellation.
func (r Routes) Maintain(ctx context.Context, stale func()) {
	tick := time.NewTicker(14 * time.Second)
	defer tick.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-tick.C:
			for _, v := range r {
				if v.mapped == nil || ctx.Err() != nil {
					continue
				}
				m, err := v.mux.GetXORMappedAddrContext(ctx, v.server, 2300*time.Millisecond)
				if ctx.Err() == nil && err == nil && m != nil && (!v.mapped.IP.Equal(m.IP) || m.Port != v.mapped.Port) {
					stale()
					return
				}
			}
		}
	}
}

// Pion gathers the local candidates from the mux. Return the server-reflexive
// counterparts only for those exact bound sockets. Do not share private LAN
// addresses in a Cloudflare pairing when a public mapping is available.
func (r Routes) Signal(sdp string, shareLocal bool) (string, error) {
	var lines []string
	seen := make(map[string]bool)
	for _, line := range strings.Split(sdp, "\r\n") {
		if line == "" || line == "a=end-of-candidates" {
			continue
		}
		if !strings.HasPrefix(line, "a=candidate:") {
			lines = append(lines, line)
			continue
		}
		c, err := ice.UnmarshalCandidate(strings.TrimPrefix(line, "a=candidate:"))
		if err != nil || c.Type() != ice.CandidateTypeHost || c.Component() != 1 || !c.NetworkType().IsUDP() {
			continue
		}
		ip := net.ParseIP(c.Address())
		for _, v := range r {
			if v.local == nil || !ip.Equal(v.local.IP) || c.Port() != v.local.Port || seen[v.local.String()] {
				continue
			}
			seen[v.local.String()] = true
			if v.mapped == nil || shareLocal {
				if Usable(ip) {
					lines = append(lines, line)
				}
				if v.mapped == nil {
					continue
				}
			}
			zero := "0.0.0.0"
			if ip.To4() == nil {
				zero = "::"
			}
			sr, err := ice.NewCandidateServerReflexive(&ice.CandidateServerReflexiveConfig{
				Network: family(ip), Component: 1, Address: v.mapped.IP.String(),
				Port: v.mapped.Port, RelAddr: zero, RelPort: 0,
			})
			if err != nil {
				return "", err
			}
			lines = append(lines, "a=candidate:"+sr.Marshal())
		}
	}
	if len(seen) == 0 {
		return "", errors.New("no bound candidate")
	}
	return strings.Join(lines, "\r\n") + "\r\na=end-of-candidates\r\n", nil
}
