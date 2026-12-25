package netpath

import (
	"context"
	"encoding/json"
	"fmt"
	"net"
	"strings"
	"testing"
	"time"

	"github.com/xiyuan748-netizen/loomfleet/direct/internal/teststun"
)

func TestSameSocket(t *testing.T) {
	for i, n := range []string{"udp4", "udp6"} {
		t.Run(n, func(t *testing.T) {
			server, ports := teststun.Loop(t, n, true)
			r := Discover(t.Context(), func(context.Context) []*net.UDPAddr { return []*net.UDPAddr{server} }, nil, time.Second)
			defer r.Close()
			v := r[i]
			if v.status != "mapped" || v.mapped == nil || v.local == nil {
				t.Fatalf("mapping failure: %v", r.Report())
			}
			p := <-ports
			if p != v.local.Port || p != v.mapped.Port || r.Transport().GetListenAddresses()[0].(*net.UDPAddr).Port != p {
				t.Fatal("STUN socket differs from ICE socket")
			}
			raw := fmt.Sprintf("v=0\r\na=candidate:123 1 udp 123 %s %d typ host\r\na=end-of-candidates\r\n", v.local.IP, p)
			answer, err := r.Signal(raw, false)
			if err != nil || strings.Count(answer, " typ srflx") != 1 ||
				strings.Contains(answer, " typ host") || !strings.Contains(answer, fmt.Sprintf("%s %d typ srflx", v.mapped.IP, p)) || strings.Count(answer, "end-of-candidates") != 1 {
				t.Fatal("bad signal")
			}
			if _, err = r.Signal(strings.Replace(raw, fmt.Sprintf(" %d typ", p), " 1 typ", 1), false); err == nil {
				t.Fatal("accepted a different port")
			}
			status, _ := json.Marshal(r.Report())
			if strings.Contains(string(status), v.mapped.IP.String()) || strings.Contains(string(status), v.local.IP.String()) {
				t.Fatal("address leaked into diagnostics")
			}
		})
	}
}

func TestTimeoutDNSAndRetry(t *testing.T) {
	no, ports := teststun.Loop(t, "udp4", false)
	yes, _ := teststun.Loop(t, "udp4", true)
	for _, tt := range []struct {
		name    string
		servers []*net.UDPAddr
		want    string
	}{
		{"dns", nil, "no-dns"},
		{"timeout", []*net.UDPAddr{no}, "no-reply"},
		{"second-answer", []*net.UDPAddr{no, yes}, "mapped"},
	} {
		t.Run(tt.name, func(t *testing.T) {
			r := Discover(t.Context(), func(context.Context) []*net.UDPAddr { return tt.servers }, []*net.UDPAddr{yes}, 450*time.Millisecond)
			defer r.Close()
			if r[0].status != tt.want || r[0].mux == nil || r.Report().DNS != (len(tt.servers) > 0) {
				t.Fatalf("unexpected result %v", r.Report())
			}
			if tt.want != "mapped" && r[0].mapped != nil {
				t.Fatal("published an unverified candidate")
			}
		})
	}
	if len(ports) == 0 {
		t.Fatal("timeout test never sent a binding request")
	}
}

func TestCancelInFlight(t *testing.T) {
	server, ports := teststun.Loop(t, "udp4", false)
	ctx, cancel := context.WithCancel(t.Context())
	defer cancel()
	done := make(chan bool)
	go func() {
		r := Discover(ctx, func(context.Context) []*net.UDPAddr { return []*net.UDPAddr{server} }, nil, 6*time.Second)
		r.Close()
		close(done)
	}()
	select {
	case <-ports:
	case <-time.After(time.Second):
		t.Fatal("no request")
	}
	cancel()
	select {
	case <-done:
	case <-time.After(time.Second):
		t.Fatal("socket still active")
	}
}
