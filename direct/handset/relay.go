package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"time"

	"github.com/xiyuan748-netizen/loomfleet/direct/internal/securelink"
)

func (s *session) runRelay(o *invitation) {
	if o.Version != 1 || !identifier(o.Ref) || o.Local || o.STUN != "" || o.SDP != "" || o.Relay == nil {
		s.stop("invalid")
		return
	}
	now := time.Now()
	if o.Expires <= now.Unix() || o.Expires > now.Unix()+300 {
		s.stop("expired")
		return
	}
	id, err := securelink.NewIdentity(false)
	if err != nil {
		s.stop("engine")
		return
	}
	link, err := securelink.New(id, o.Ref, false, *o.Relay)
	if err != nil {
		s.stop("invalid")
		return
	}
	var key *securelink.RoutingKey
	ready := event{Kind: "ready", Cert: id.Public()}
	if o.Remember {
		key, err = securelink.NewRoutingKey()
		if err != nil {
			s.stop("engine")
			return
		}
		ready.Public = key.Public()
	}
	s.relay.Store(link)
	s.staged.Store(true)
	s.emit(ready)
	expires := time.Unix(o.Expires, 0)
	select {
	case <-s.ctx.Done():
		return
	case <-time.After(time.Until(expires)):
		s.stop("expired")
		return
	case <-s.start:
	}
	// The device keys never pass through a WebView. The controller receives
	// their public parts, then returns a narrowly scoped routing delegation.
	enroll := func(grant string, until int64) error {
		if key == nil || (until != 0 && until <= time.Now().Unix()) || link.Remember(key, grant) != nil {
			return securelink.ErrInvalid
		}
		d := securelink.Device{Key: id.Local(), RouteSeed: key.Local(), Room: o.Ref, URL: o.Relay.URL, Peer: o.Relay.Cert, Grant: grant, Expires: until}
		s.emit(event{Kind: "store", Device: &d})
		key = nil
		return nil
	}
	end := time.Now().Add(110 * time.Second)
	if expires.Before(end) {
		end = expires
	}
	s.relayLoop(link, end, enroll)
}

func (s *session) resume(d *securelink.Device) {
	link, err := securelink.Reopen(*d)
	if err != nil {
		if errors.Is(err, securelink.ErrExpired) {
			s.stop("expired")
		} else {
			s.stop("unreadable")
		}
		return
	}
	s.relay.Store(link)
	s.staged.Store(true)
	s.emit(event{Kind: "resuming"})
	s.relayLoop(link, time.Now().Add(time.Minute), nil)
}

func (s *session) relayLoop(link *securelink.Link, end time.Time, enroll func(string, int64) error) {
	stage := func(phase string) {
		if phase == "open" && !s.up.Swap(true) {
			s.emit(event{Kind: "open"})
		} else {
			s.emit(event{Kind: "progress", Reason: phase})
		}
	}
	receive := func(data []byte) error {
		// Strip the grant before the board reaches JavaScript, even on a
		// duplicate or malformed enrollment response.
		if bytes.Contains(data, []byte(`"phone_grant"`)) {
			var env struct {
				ID   uint32                     `json:"id"`
				Body map[string]json.RawMessage `json:"body"`
			}
			if json.Unmarshal(data, &env) != nil {
				return securelink.ErrInvalid
			}
			if blob, ok := env.Body["phone_grant"]; ok {
				var grant string
				var until int64
				if enroll == nil || json.Unmarshal(blob, &grant) != nil || json.Unmarshal(env.Body["expires"], &until) != nil ||
					string(env.Body["paired"]) != "true" || string(env.Body["trusted"]) != "true" || enroll(grant, until) != nil {
					return securelink.ErrInvalid
				}
				delete(env.Body, "phone_grant")
				var err error
				data, err = json.Marshal(env)
				if err != nil {
					return securelink.ErrInvalid
				}
				enroll = nil
			}
		}
		for len(data) > 0 {
			n := min(len(data), 12<<10)
			s.emit(event{Kind: "chunk", Data: data[:n]})
			data = data[n:]
		}
		s.emit(event{Kind: "finish"})
		return s.ctx.Err()
	}
	err := link.Run(s.ctx, end, s.rebind, receive, stage)
	switch {
	case errors.Is(err, securelink.ErrClosed):
		s.stop("revoked")
	case errors.Is(err, securelink.ErrInvalid):
		s.stop("invalid")
	case s.up.Load():
		s.stop("offline")
	default:
		s.stop("relay_timeout")
	}
}
