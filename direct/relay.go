package main

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"io"
	"time"

	"github.com/xiyuan748-netizen/loomfleet/direct/internal/securelink"
)

func runRelay(scanner *bufio.Scanner, output io.Writer, first instruction) error {
	if first.Op != "offer" || first.STUN != "" || first.Local || first.SDP != "" ||
		first.Relay.Cert != "" || !first.Relay.Valid(first.Ref, true, time.Now()) {
		return denied
	}
	var id *securelink.Identity
	var err error
	if first.Identity != nil {
		if !first.Remember {
			return denied
		}
		id, err = securelink.Restore(*first.Identity, true)
	} else {
		id, err = securelink.NewIdentity(true)
	}
	if err != nil {
		return err
	}
	emit := json.NewEncoder(output).Encode
	offer := notify{"event": "offer", "cert": id.Public()}
	if first.Remember && first.Identity == nil {
		offer["identity"] = id.Local()
	}
	if err = emit(offer); err != nil {
		return err
	}
	answer, err := receive(scanner)
	if err != nil || answer.Op == "close" {
		return nil
	}
	if answer.Op != "answer" || answer.SDP != "" || answer.Relay != nil {
		return denied
	}
	route := *first.Relay
	route.Cert = answer.Cert
	link, err := securelink.New(id, first.Ref, true, route)
	if err != nil {
		return denied
	}
	if first.Identity != nil {
		link.Standby()
	}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	go func() {
		defer cancel()
		for {
			msg, err := receive(scanner)
			if err != nil || msg.Op == "close" || ctx.Err() != nil {
				return
			}
			switch msg.Op {
			case "reply":
				// An old browser request may complete after its socket was
				// lost. Drop that response, keeping the new connection alive.
				if errors.Is(link.Send(msg.Result), securelink.ErrInvalid) {
					return
				}
			case "standby":
				if !first.Remember {
					return
				}
				link.Standby()
			case "revoke":
				link.Revoke()
				return
			case "renew":
				if link.Renew(msg.HubTicket, msg.PhoneTicket) != nil {
					return
				}
			default:
				return
			}
		}
	}()
	firstOpen := true
	stage := func(phase string) {
		msg := notify{"event": "progress", "stage": phase}
		if phase == "open" && firstOpen {
			firstOpen = false
			msg = notify{"event": "connected", "local": "cloudflare", "remote": "cloudflare"}
		}
		if emit(msg) != nil {
			cancel()
		}
	}
	receiveRequest := func(data []byte) error {
		envelope, err := parseRequest(data)
		if err != nil {
			return denied
		}
		return emit(notify{"event": "request", "id": envelope.ID, "body": envelope.Body})
	}
	err = link.Run(ctx, time.Now().Add(110*time.Second), nil, receiveRequest, stage)
	if errors.Is(err, securelink.ErrClosed) {
		return nil
	}
	return err
}
