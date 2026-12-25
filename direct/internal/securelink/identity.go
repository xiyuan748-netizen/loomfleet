// Package securelink connects a single controller to one invited phone.
// Outer TLS authenticates the Cloudflare hostname. Inner TLS authenticates
// the two devices using the exact leaf certificates exchanged out of band.
package securelink

import (
	"crypto/ed25519"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/base64"
	"errors"
	"math/big"
	"regexp"
	"strconv"
	"time"
)

var (
	ErrInvalid = errors.New("invalid relay")
	ErrClosed  = errors.New("revoked")
	ErrOffline = errors.New("offline")
	endpoint   = regexp.MustCompile(`^wss://loomfleet(-[a-z0-9][a-z0-9-]{0,51}[a-z0-9]\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.workers\.dev|\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.[a-z]{2,63})/v1$`)
	token      = regexp.MustCompile(`^lf1\.([a-f0-9]{32})\.(hub|phone)\.([0-9]{10})\.[a-zA-Z0-9_-]{86}$`)
)

const service = "loomfleet-phone.invalid"

type Route struct {
	URL    string `json:"url"`
	Ticket string `json:"ticket"`
	Cert   string `json:"cert,omitempty"`
}

func ticketTime(s, room string, hub bool) int64 {
	fields := token.FindStringSubmatch(s)
	if fields == nil || fields[1] != room || (fields[2] == "hub") != hub {
		return 0
	}
	until, _ := strconv.ParseInt(fields[3], 10, 64)
	return until
}

func (r Route) Valid(room string, hub bool, now time.Time) bool {
	until := ticketTime(r.Ticket, room, hub)
	return endpoint.MatchString(r.URL) && len(r.URL) < 260 && until > now.Unix() && until <= now.Unix()+900
}

type Identity struct{ cert tls.Certificate }

func NewIdentity(hub bool) (*Identity, error) {
	pub, key, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		return nil, err
	}
	serial, err := rand.Int(rand.Reader, new(big.Int).Lsh(big.NewInt(1), 126))
	if err != nil {
		return nil, err
	}
	usage, label := x509.ExtKeyUsageClientAuth, "Loomfleet phone"
	if hub {
		usage, label = x509.ExtKeyUsageServerAuth, "Loomfleet controller"
	}
	now := time.Now()
	tmpl := &x509.Certificate{
		SerialNumber: serial.Add(serial, big.NewInt(1)),
		Subject:      pkix.Name{CommonName: label},
		DNSNames:     []string{service},
		NotBefore:    now.Add(-10 * time.Minute), NotAfter: now.AddDate(10, 0, 0),
		KeyUsage: x509.KeyUsageDigitalSignature, ExtKeyUsage: []x509.ExtKeyUsage{usage},
		BasicConstraintsValid: true,
	}
	raw, err := x509.CreateCertificate(rand.Reader, tmpl, tmpl, pub, key)
	if err != nil {
		return nil, err
	}
	cert := tls.Certificate{Certificate: [][]byte{raw}, PrivateKey: key}
	return &Identity{cert: cert}, nil
}

func (i *Identity) Public() string {
	return base64.RawURLEncoding.EncodeToString(i.cert.Certificate[0])
}

func peerCertificate(hub bool, remote string) (*x509.Certificate, error) {
	if len(remote) < 160 || len(remote) > 1024 {
		return nil, ErrInvalid
	}
	der, err := base64.RawURLEncoding.Strict().DecodeString(remote)
	if err != nil || base64.RawURLEncoding.EncodeToString(der) != remote {
		return nil, ErrInvalid
	}
	leaf, err := x509.ParseCertificate(der)
	use := x509.ExtKeyUsageServerAuth
	if hub {
		use = x509.ExtKeyUsageClientAuth
	}
	if err != nil || leaf.IsCA || leaf.PublicKeyAlgorithm != x509.Ed25519 ||
		leaf.KeyUsage != x509.KeyUsageDigitalSignature || len(leaf.ExtKeyUsage) != 1 ||
		leaf.ExtKeyUsage[0] != use || leaf.VerifyHostname(service) != nil ||
		leaf.CheckSignature(leaf.SignatureAlgorithm, leaf.RawTBSCertificate, leaf.Signature) != nil {
		return nil, ErrInvalid
	}
	return leaf, nil
}

func (i *Identity) config(hub bool, remote string) (*tls.Config, error) {
	if remote == i.Public() {
		return nil, ErrInvalid
	}
	leaf, err := peerCertificate(hub, remote)
	if err != nil {
		return nil, err
	}
	roots := x509.NewCertPool()
	roots.AddCert(leaf)
	cfg := &tls.Config{
		Certificates:           []tls.Certificate{i.cert},
		MinVersion:             tls.VersionTLS13,
		NextProtos:             []string{"loomfleet-phone-v1"},
		SessionTicketsDisabled: true,
		VerifyConnection: func(state tls.ConnectionState) error {
			if len(state.PeerCertificates) != 1 || !state.PeerCertificates[0].Equal(leaf) ||
				state.NegotiatedProtocol != "loomfleet-phone-v1" {
				return ErrInvalid
			}
			return nil
		},
	}
	if hub {
		cfg.ClientAuth = tls.RequireAndVerifyClientCert
		cfg.ClientCAs = roots
	} else {
		cfg.ServerName = service
		cfg.RootCAs = roots
	}
	return cfg, nil
}
