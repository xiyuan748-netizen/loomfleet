package securelink

import (
	"context"
	"crypto/ed25519"
	"encoding/base64"
	"errors"
	"net"
	"strconv"
	"strings"
	"testing"
	"time"
)

func TestRestoreOnlyExactKeyAndRole(t *testing.T) {
	for _, hub := range []bool{false, true} {
		id, err := NewIdentity(hub)
		if err != nil {
			t.Fatal(err)
		}
		local := id.Local()
		restored, err := Restore(local, hub)
		if err != nil || restored.Public() != id.Public() {
			t.Fatal("restore failed")
		}
		if _, err = Restore(local, !hub); err == nil {
			t.Fatal("cross-role key")
		}
		other, _ := NewIdentity(hub)
		for _, bad := range []LocalKey{{}, {local.Leaf, other.Local().Seed}, {other.Public(), local.Seed}, {local.Leaf, local.Seed + "\n"}, {local.Leaf + "x", local.Seed}} {
			if _, err = Restore(bad, hub); err == nil {
				t.Fatal("accepted incorrect key")
			}
		}
	}
}

func sampleDevice(t *testing.T) (Device, *Identity) {
	t.Helper()
	phone, err := NewIdentity(false)
	if err != nil {
		t.Fatal(err)
	}
	hub, err := NewIdentity(true)
	if err != nil {
		t.Fatal(err)
	}
	routing, err := NewRoutingKey()
	if err != nil {
		t.Fatal(err)
	}
	return Device{Key: phone.Local(), RouteSeed: routing.Local(), Room: room, URL: sample,
		Peer: hub.Public(), Grant: "lf2." + room + ".phone." + routing.Public() + "." + base64.RawURLEncoding.EncodeToString(make([]byte, 64))}, hub
}
func TestFreshProofAndNoAuthorityFromOtherRoom(t *testing.T) {
	d, _ := sampleDevice(t)
	l, err := Reopen(d)
	if err != nil || l == nil || l.hub || !l.trusted.Load() {
		t.Fatal("cannot load phone")
	}
	proof := l.issuer.Load().ticket()
	parts := strings.Split(proof, ".")
	if len(parts) != 7 || !strings.HasPrefix(proof, d.Grant+".") {
		t.Fatal("scope")
	}
	public, _ := base64.RawURLEncoding.DecodeString(parts[3])
	signature, _ := base64.RawURLEncoding.DecodeString(parts[6])
	expiry, _ := strconv.ParseInt(parts[5], 10, 64)
	if expiry < time.Now().Unix()+90 || expiry > time.Now().Unix()+120 || !ed25519.Verify(public, []byte(strings.Join(parts[:6], ".")), signature) {
		t.Fatal("invalid proof")
	}
	if strings.Contains(proof, d.RouteSeed) || strings.Contains(proof, d.Key.Seed) || strings.Contains(proof, d.Key.Leaf) {
		t.Fatal("private proof")
	}
	for _, mutate := range []func(*Device){
		func(v *Device) { v.Room = strings.Repeat("a", 32) }, func(v *Device) { v.Grant = strings.ReplaceAll(v.Grant, ".phone.", ".hub.") },
		func(v *Device) { v.URL = "ws://localhost/v1" }, func(v *Device) { v.Peer = v.Key.Leaf },
		func(v *Device) { v.Expires = 1 }, func(v *Device) { v.RouteSeed = v.Key.Seed },
		func(v *Device) { v.Key.Seed = v.RouteSeed }, func(v *Device) { v.Grant = "" }, func(v *Device) { v.Grant += "." },
	} {
		bad := d
		mutate(&bad)
		if _, err := Reopen(bad); err == nil {
			t.Fatal("invalid stored profile accepted")
		}
	}
}

func TestSavedSessionIgnoresGuestWindowButHonorsRevoke(t *testing.T) {
	d, id := sampleDevice(t)
	h, err := New(id, room, true, Route{sample, stub(true, 9*time.Minute), d.Key.Leaf})
	if err != nil {
		t.Fatal(err)
	}
	h.Standby()
	f, err := Reopen(d)
	if err != nil {
		t.Fatal(err)
	}
	a, b := joinedPipe()
	h.dial = func(context.Context, string, string) (net.Conn, error) { return a, nil }
	f.dial = func(context.Context, string, string) (net.Conn, error) { return b, nil }
	parent, cancel := context.WithTimeout(context.Background(), 4*time.Second)
	defer cancel()
	server, stop := context.WithCancel(parent)
	defer stop()
	opened := make(chan struct{}, 2)
	ready := func(stage string) {
		if stage == "open" {
			opened <- struct{}{}
		}
	}
	packet := func(body []byte) error { return nil }
	done := make(chan error, 2)
	ended := time.Now().Add(-time.Hour)
	go func() { done <- h.Run(server, ended, nil, packet, ready) }()
	go func() { done <- f.Run(parent, ended, nil, packet, ready) }()
	for range 2 {
		select {
		case <-opened:
		case <-parent.Done():
			t.Fatal("failed to resume")
		}
	}
	h.Revoke()
	stop()
	for range 2 {
		select {
		case err := <-done:
			if !errors.Is(err, ErrClosed) {
				t.Fatalf("no signed close: %v", err)
			}
		case <-parent.Done():
			t.Fatal("authenticated revocation was not received")
		}
	}
}
