package netpath

import (
	"sync/atomic"
	"time"

	"github.com/pion/ice/v4"
	"github.com/pion/stun/v4"
	"github.com/pion/webrtc/v4"
)

// Progress contains only milestones. Do not retain IPs, credentials, SDP,
// payloads or any cross-session identifier.
type Progress struct {
	inbound  atomic.Bool
	selected atomic.Bool
	secure   atomic.Bool
	lost     atomic.Bool
}

func (p *Progress) Configure(s *webrtc.SettingEngine, controller bool) error {
	s.SetSCTPRTOMax(3 * time.Second)
	if controller {
		// Pion tests new peer-reflexive addresses after the phone moves to another
		// default route. An authenticated request alone cannot move the pair.
		if err := s.SetICERenomination(webrtc.WithRenominationInterval(6 * time.Second)); err != nil {
			return err
		}
	}
	s.SetICEBindingRequestHandler(func(_ *stun.Message, local, remote ice.Candidate, pair *ice.CandidatePair) bool {
		p.inbound.Store(true)
		if !controller || !p.lost.Load() || !p.secure.Load() || pair == nil ||
			!local.NetworkType().IsUDP() || remote.Type() != ice.CandidateTypePeerReflexive {
			return false
		}
		// The binding callback runs after Pion validates username and integrity.
		// Require an authenticated response to our own recent check as well.
		return pair.RequestsReceived() >= 2 && pair.ResponsesReceived() > 0 && time.Since(pair.LastResponseReceivedAt()) < 7*time.Second
	})
	return nil
}

func (p *Progress) Observe(pc *webrtc.PeerConnection) {
	pc.OnICEConnectionStateChange(func(state webrtc.ICEConnectionState) {
		switch state {
		case webrtc.ICEConnectionStateConnected, webrtc.ICEConnectionStateCompleted:
			p.selected.Store(true)
			p.lost.Store(false)
		case webrtc.ICEConnectionStateDisconnected:
			if p.selected.Load() {
				p.lost.Store(true)
			}
		}
	})
}

func (p *Progress) Check(pc *webrtc.PeerConnection, opened bool) string {
	if pc.SCTP() != nil && pc.SCTP().Transport().State() == webrtc.DTLSTransportStateConnected {
		p.secure.Store(true)
	}
	if opened {
		p.secure.Store(true)
	}
	switch {
	case p.lost.Load() && opened:
		return "interrupted"
	case opened:
		return "open"
	case p.secure.Load():
		return "data"
	case p.selected.Load():
		return "dtls"
	case p.inbound.Load():
		return "inbound"
	default:
		return "checking"
	}
}
