package securelink

import (
	"crypto/ed25519"
	"crypto/rand"
	"crypto/tls"
	"encoding/base64"
	"errors"
	"strconv"
	"strings"
	"time"
)

// LocalKey is only passed to the controller's private stdin/stdout or the
// app's Android Keystore wrapper. Never serialize it on a network stream.
type LocalKey struct {
	Leaf string `json:"leaf"`
	Seed string `json:"seed"`
}

func (i *Identity) Local() LocalKey {
	return LocalKey{Leaf: i.Public(), Seed: base64.RawURLEncoding.EncodeToString(i.cert.PrivateKey.(ed25519.PrivateKey).Seed())}
}

func Restore(local LocalKey, hub bool) (*Identity, error) {
	raw, err := base64.RawURLEncoding.Strict().DecodeString(local.Seed)
	if err != nil || len(raw) != ed25519.SeedSize || base64.RawURLEncoding.EncodeToString(raw) != local.Seed {
		return nil, ErrInvalid
	}
	// Reuse the peer checks, reversing roles to check our local key.
	leaf, err := peerCertificate(!hub, local.Leaf)
	key := ed25519.NewKeyFromSeed(raw)
	now := time.Now()
	if err != nil || !key.Public().(ed25519.PublicKey).Equal(leaf.PublicKey) ||
		now.Before(leaf.NotBefore) || !now.Before(leaf.NotAfter) {
		return nil, ErrInvalid
	}
	return &Identity{cert: tls.Certificate{Certificate: [][]byte{leaf.Raw}, PrivateKey: key, Leaf: leaf}}, nil
}

// The routing key is independent of the TLS client key. Its delegation
// covers one room and the phone role. Only a short proof goes to the relay.
type RoutingKey struct{ key ed25519.PrivateKey }
type authorization struct {
	key   *RoutingKey
	grant string
}

func NewRoutingKey() (*RoutingKey, error) {
	_, k, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		return nil, err
	}
	return &RoutingKey{key: k}, nil
}
func (k *RoutingKey) Public() string {
	return base64.RawURLEncoding.EncodeToString(k.key.Public().(ed25519.PublicKey))
}
func (k *RoutingKey) Local() string {
	return base64.RawURLEncoding.EncodeToString(k.key.Seed())
}

func restoreRouting(seed string) (*RoutingKey, error) {
	raw, err := base64.RawURLEncoding.Strict().DecodeString(seed)
	if err != nil || len(raw) != ed25519.SeedSize || base64.RawURLEncoding.EncodeToString(raw) != seed {
		return nil, ErrInvalid
	}
	return &RoutingKey{key: ed25519.NewKeyFromSeed(raw)}, nil
}
func (a *authorization) ticket() string {
	prefix := a.grant + "." + strconv.FormatInt(time.Now().Unix()+120, 10)
	return prefix + "." + base64.RawURLEncoding.EncodeToString(ed25519.Sign(a.key.key, []byte(prefix)))
}

// Device is stored solely by the platform wrapper in app-private encrypted
// storage. It is never part of a QR code, board response, or public session.
type Device struct {
	Key       LocalKey `json:"key"`
	RouteSeed string   `json:"route_seed"`
	Room      string   `json:"room"`
	URL       string   `json:"url"`
	Peer      string   `json:"peer"`
	Grant     string   `json:"grant"`
	Expires   int64    `json:"expires"`
}

func (l *Link) Remember(k *RoutingKey, grant string) error {
	if l.hub || k == nil {
		return ErrInvalid
	}
	prefix := "lf2." + l.room + ".phone." + k.Public() + "."
	if !strings.HasPrefix(grant, prefix) || len(grant) != len(prefix)+86 {
		return ErrInvalid
	}
	sig, err := base64.RawURLEncoding.Strict().DecodeString(grant[len(prefix):])
	if err != nil || len(sig) != ed25519.SignatureSize {
		return ErrInvalid
	}
	l.issuer.Store(&authorization{key: k, grant: grant})
	l.trusted.Store(true)
	return nil
}

func Reopen(d Device) (*Link, error) {
	if d.Expires != 0 && time.Now().Unix() >= d.Expires {
		return nil, ErrExpired
	}
	id, err := Restore(d.Key, false)
	if err != nil {
		return nil, err
	}
	k, err := restoreRouting(d.RouteSeed)
	if err != nil || k.Local() == d.Key.Seed {
		return nil, ErrInvalid
	}
	link, err := pinned(id, d.Room, false, Route{URL: d.URL, Cert: d.Peer})
	if err != nil {
		return nil, err
	}
	if err = link.Remember(k, d.Grant); err != nil {
		return nil, err
	}
	return link, nil
}

// A remembered hub remains reachable while the app is closed. The controller
// still supplies fresh, short-lived hub tickets locally.
func (l *Link) Standby() {
	if l.hub {
		l.trusted.Store(true)
	}
}
func (l *Link) Revoke() {
	if l.hub {
		l.revoked.Store(true)
	}
}

var ErrExpired = errors.New("expired")
