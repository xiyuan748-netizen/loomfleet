// Dedicated to Loomfleet's phone protocol. Only a *public* verification key is
// deployed. No origin, URL forwarding, app commands, persistent queues or logs.
import { DurableObject } from "cloudflare:workers";

const encoder = new TextEncoder();
const denied = (status = 403) =>
  new Response(null, { status, headers: { "Cache-Control": "no-store" } });

function bytes(s) {
  return Uint8Array.from(
    atob(s.replace(/-/g, "+").replace(/_/g, "/")),
    (c) => c.charCodeAt(0),
  );
}

// lf1 remains the invitation and controller path. lf2 grants a device's
// separate routing key one phone role in one room. A captured delegation
// cannot reopen a socket without a fresh device signature. Neither replaces
// validation of both pinned TLS certificates by the endpoints.
async function check(header, publicKey) {
  if (!header || header.length > 328) return;
  const invite = /^Bearer (lf1\.([0-9a-f]{32})\.(hub|phone)\.([0-9]{10}))\.([A-Za-z0-9_-]{86})$/.exec(header);
  const proof = !invite && /^Bearer ((lf2\.([a-f0-9]{32})\.phone\.([A-Za-z0-9_-]{43}))\.([A-Za-z0-9_-]{86})\.([0-9]{10}))\.([A-Za-z0-9_-]{86})$/.exec(header);
  if (!invite && !proof) return;
  const expiry = Number(invite ? invite[4] : proof[6]);
  const now = Math.floor(Date.now() / 1000);
  if (expiry <= now || expiry > now + (invite ? 660 : 180)) return;
  async function valid(pub, signature, text) {
    const key = await crypto.subtle.importKey(
      "raw", bytes(pub), "Ed25519", false, ["verify"],
    );
    return crypto.subtle.verify("Ed25519", key, bytes(signature), encoder.encode(text));
  }
  if (invite) {
    const [, text, room, role, , signature] = invite;
    if (await valid(publicKey, signature, text)) return { room, role };
    return;
  }
  const [, request, grant, room, device, ownerSig, , deviceSig] = proof;
  if (await valid(publicKey, ownerSig, grant) && await valid(device, deviceSig, request))
    return { room, role: "phone", returning: true };
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (req.method !== "GET" || url.pathname !== "/v1" || url.search ||
        (url.protocol !== "https:" && url.hostname !== "127.0.0.1"))
      return denied(404);
    if (req.headers.get("Upgrade")?.toLowerCase() !== "websocket")
      return denied(426);
    let peer;
    try {
      peer = await check(req.headers.get("Authorization"), env.ACCESS_PUBLIC_KEY);
    } catch {
      return denied();
    }
    if (!peer) return denied();
    // The object sees only the route and role. Never forward credentials, IP
    // headers or application data in a URL, nor accept caller-supplied tags.
    return env.MATCH.getByName("loomfleet-v1").fetch("https://match.invalid/v1", {
      headers: { Upgrade: "websocket", "LF-Room": peer.room, "LF-Role": peer.role,
        "LF-Returning": peer.returning ? "yes" : "no" },
    });
  },
};

function close(ws) {
  if (ws?.readyState === WebSocket.OPEN) {
    try {
      ws.close(4001, "Pair ended");
    } catch { /* The network is already gone. */ }
  }
}

export class PhonePair extends DurableObject {
  live(room, role) {
    return this.ctx.getWebSockets(room + ":" + role)
      .filter((ws) => ws.readyState === WebSocket.OPEN);
  }
  other(meta) {
    return this.live(meta.room, meta.role === "hub" ? "phone" : "hub");
  }
  partner(meta) {
    return meta.pair && this.other(meta).find(
      (other) => other.deserializeAttachment()?.pair === meta.pair,
    );
  }
  drop(ws) {
    // A delayed close event must not tear down a new connection.
    const info = ws.deserializeAttachment();
    if (info) close(this.partner(info));
    close(ws);
  }
  fetch(req) {
    const room = req.headers.get("LF-Room");
    const role = req.headers.get("LF-Role");
    if (!room || !/^[a-f0-9]{32}$/.test(room) || !["hub", "phone"].includes(role))
      return denied();
    // A returning phone cannot establish or keep a room alive on its own.
    if (req.headers.get("LF-Returning") === "yes" &&
        (role !== "phone" || !this.live(room, "hub").length)) return denied(409);
    for (const old of this.live(room, role)) this.drop(old);
    const meta = { room, role };
    const other = this.other(meta).find((ws) => !ws.deserializeAttachment()?.pair);
    const [client, socket] = Object.values(new WebSocketPair());
    this.ctx.acceptWebSocket(socket, [room + ":" + role]);
    if (other) meta.pair = crypto.randomUUID();
    socket.serializeAttachment(meta);
    if (other) {
      other.serializeAttachment({ ...other.deserializeAttachment(), pair: meta.pair });
      try {
        // No data is sent before both roles arrive. The next bytes must be the
        // endpoints' own mutually authenticated TLS session.
        other.send(new Uint8Array([1]));
        socket.send(new Uint8Array([1]));
      } catch {
        this.drop(socket);
      }
    }
    return new Response(null, { status: 101, webSocket: client });
  }
  webSocketMessage(ws, message) {
    const info = ws.deserializeAttachment();
    const other = info && this.partner(info);
    if (!other || !(message instanceof ArrayBuffer) || !message.byteLength ||
        message.byteLength > 65536)
      return this.drop(ws);
    try {
      other.send(message);
    } catch {
      this.drop(ws);
    }
  }
  webSocketClose(ws) { this.drop(ws); }
  webSocketError(ws) { this.drop(ws); }
}
