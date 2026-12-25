// Two separate invitation types. A direct offer cannot enable a relay.
const encoder = new TextEncoder();
const decoder = new TextDecoder("utf-8", { fatal: true });
const signalLimit = 32768;
const replyLimit = 8 * 1024 * 1024;
function requireValue(ok, reason = "invalid") {
  if (!ok) throw new Error(reason);
}

async function compress(data, direction) {
  const stream = new Blob([data]).stream().pipeThrough(direction);
  const reader = stream.getReader();
  const chunks = [];
  let size = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.length;
      requireValue(size <= signalLimit);
      chunks.push(value);
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
  const result = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    result.set(chunk, offset);
    offset += chunk.length;
  }
  return result;
}
export async function invitation(text) {
  requireValue(text.length <= signalLimit && /^LF1\.[\w-]+$/.test(text));
  const b64 = text.slice(4).replaceAll("-", "+").replaceAll("_", "/");
  const bytes = Uint8Array.from(atob(b64), (x) => x.charCodeAt(0));
  const body = await compress(bytes, new DecompressionStream("deflate"));
  const offer = JSON.parse(decoder.decode(body));
  requireValue(
    offer?.v === 1 &&
      typeof offer.ref === "string" &&
      /^[a-f0-9]{32}$/.test(offer.ref),
  );
  requireValue(Number.isSafeInteger(offer.expires));
  const left = offer.expires - Date.now() / 1000;
  requireValue(left > 0 && left < 300, "expired");
  if (Object.hasOwn(offer, "relay")) {
    const r = offer.relay;
    requireValue(
      !Object.hasOwn(offer, "sdp") &&
        offer.stun === "" &&
        offer.local === false &&
        r &&
        typeof r.url === "string" &&
        r.url.length < 260 &&
        /^wss:\/\/loomfleet(?:-[a-z0-9][a-z0-9-]{0,51}[a-z0-9]\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.workers\.dev|\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.[a-z]{2,63})\/v1$/.test(
          r.url,
        ) &&
        typeof r.ticket === "string" &&
        /^lf1\.[0-9a-f]{32}\.phone\.\d{10}\.[A-Za-z0-9_-]{86}$/.test(
          r.ticket,
        ) &&
        r.ticket.split(".")[1] === offer.ref &&
        typeof r.cert === "string" &&
        /^[A-Za-z0-9_-]{160,1024}$/.test(r.cert),
    );
    return offer;
  }
  requireValue(
    typeof offer.sdp === "string" &&
      offer.sdp.length < 24576 &&
      offer.sdp.startsWith("v=0\r\n"),
  );
  requireValue(
    typeof offer.local === "boolean" && typeof offer.stun === "string",
  );
  requireValue(
    offer.stun === "" ||
      (!offer.local &&
        offer.stun.length <= 270 &&
        /^stun:(?:[a-z0-9.-]+|\[[a-f0-9:]+\]):[1-9]\d{0,4}$/i.test(
          offer.stun,
        ) &&
        Number(offer.stun.split(":").at(-1)) <= 65535),
  );
  const lines = offer.sdp.split(/\r?\n/);
  const media = lines.filter((l) => l.startsWith("m="));
  requireValue(
    media.length === 1 &&
      /^m=application \d+ UDP\/DTLS\/SCTP webrtc-datachannel$/.test(media[0]),
  );
  const candidates = lines.filter((l) => l.startsWith("a=candidate:"));
  requireValue(candidates.length > 0 && candidates.length <= 64);
  for (const c of candidates) {
    requireValue(
      /^a=candidate:\S+ [12] udp \d+ [\da-f.:]+ \d+ typ (host|srflx)( |$)/i.test(
        c,
      ),
    );
  }
  requireValue(!/\btyp relay\b/i.test(offer.sdp));
  return offer;
}
export async function answer(ref, sdp, cert) {
  const json = JSON.stringify(
    cert ? { v: 1, ref, relay_cert: cert } : { v: 1, ref, sdp },
  );
  const bytes = await compress(
    encoder.encode(json),
    new CompressionStream("deflate"),
  );
  const code =
    "LFA1." +
    btoa(String.fromCharCode(...bytes))
      .replaceAll("+", "-")
      .replaceAll("/", "_")
      .replace(/=+$/, "");
  requireValue(code.length <= signalLimit);
  return code;
}

function gather(pc) {
  if (pc.iceGatheringState === "complete") return;
  return new Promise((resolve) => {
    const timeout = setTimeout(done, 9800);
    function check() {
      if (pc.iceGatheringState === "complete") done();
    }
    function done() {
      clearTimeout(timeout);
      pc.removeEventListener("icegatheringstatechange", check);
      resolve();
    }
    pc.addEventListener("icegatheringstatechange", check);
    check();
  });
}

export class Link {
  constructor(lost) {
    this.lost = lost;
    this.pending = new Map();
    this.number = 0;
    this.closed = false;
  }
  end(reason) {
    if (this.closed) return;
    this.closed = true;
    clearTimeout(this.timeout);
    this.candidates = [];
    for (const req of this.pending.values()) req.reject(new Error("offline"));
    this.pending.clear();
    this.channel?.close();
    this.pc?.close();
    if (reason) this.lost(reason);
  }
  async prepare(offer, opened) {
    const pc = new RTCPeerConnection({
      iceServers: offer.stun ? [{ urls: offer.stun }] : [],
      iceTransportPolicy: "all",
      bundlePolicy: "max-bundle",
    });
    this.pc = pc;
    this.timeout = setTimeout(
      () => this.end("expired"),
      Math.max(1000, offer.expires * 1000 - Date.now()),
    );
    pc.onconnectionstatechange = () => {
      if (pc.connectionState === "failed" || pc.connectionState === "closed") {
        this.end(
          this.up
            ? "offline"
            : !this.started
              ? "waiting"
              : this.missingMapping
                ? "mapping"
                : "timeout",
        );
      }
    };
    pc.ondatachannel = (event) => this.attach(event.channel, opened, pc);
    // Local gathering needs a remote offer. Withhold the hub addresses
    // and end marker so scanning time does not consume the outbound ICE checks.
    this.candidates = [];
    const base = offer.sdp
      .split(/\r?\n/)
      .filter((line) => {
        if (line.startsWith("a=candidate:")) {
          this.candidates.push({ candidate: line.slice(2), sdpMLineIndex: 0 });
          return false;
        }
        return line !== "a=end-of-candidates";
      })
      .join("\r\n");
    await pc.setRemoteDescription({ type: "offer", sdp: base });
    await pc.setLocalDescription(await pc.createAnswer());
    await gather(pc);
    requireValue(!this.closed, "timeout");
    const sdp = pc.localDescription.sdp
      .split("\r\n")
      .filter((l) => {
        if (!l.startsWith("a=candidate:")) return true;
        const c = l.split(" ");
        if (c[2]?.toLowerCase() !== "udp" || !["host", "srflx"].includes(c[7]))
          return false;
        // A loopback test peer can learn a source address from its own ICE
        // checks. Never send it a candidate on the phone's other interfaces.
        if (offer.local) return false;
        return (
          /^[0-9a-f.:]+$/i.test(c[4]) &&
          !/^(?:fe[89ab]|127\.|169\.254\.|::1$)/i.test(c[4])
        );
      })
      .join("\r\n");
    this.missingMapping = Boolean(offer.stun && !sdp.includes(" typ srflx"));
    this.hostMissing = Boolean(offer.stun && !offer.sdp.includes(" typ srflx"));
    return answer(offer.ref, sdp);
  }
  // Both Android engines use this ordered channel and the same bounded framing.
  async attach(c, opened, pc) {
    if (
      this.channel ||
      c.label !== "loomfleet-phone-v1" ||
      !c.ordered ||
      c.maxRetransmits != null ||
      c.maxPacketLifeTime != null
    ) {
      c.close();
      this.end("invalid");
      return;
    }
    this.channel = c;
    c.binaryType = "arraybuffer";
    c.onclose = () => this.end(this.leaving ? "left" : "revoked");
    c.onerror = () => this.end("offline");
    const pieces = [];
    let count = 0;
    c.onmessage = (e) => {
      try {
        if (e.data instanceof ArrayBuffer) {
          requireValue(e.data.byteLength > 0 && e.data.byteLength <= 16384);
          count += e.data.byteLength;
          requireValue(count <= replyLimit && pieces.length < 1024);
          pieces.push(new Uint8Array(e.data));
          return;
        }
        requireValue(e.data === "." && count > 0);
        const buffer = new Uint8Array(count);
        let at = 0;
        for (const x of pieces) {
          buffer.set(x, at);
          at += x.length;
        }
        pieces.length = 0;
        count = 0;
        const packet = JSON.parse(decoder.decode(buffer));
        const call = this.pending.get(packet.id);
        if (!call) return;
        this.pending.delete(packet.id);
        if (packet.body?.error) call.reject(new Error(packet.body.error));
        else call.resolve(packet.body);
      } catch {
        this.end("invalid");
      }
    };
    let up = false;
    const connected = async () => {
      if (up || this.closed) return;
      up = true;
      try {
        if (pc) {
          const stats = await pc.getStats();
          stats.forEach((r) => {
            if (
              r.type === "candidate-pair" &&
              r.state === "succeeded" &&
              (r.nominated || r.selected)
            ) {
              const types = [r.localCandidateId, r.remoteCandidateId].map(
                (id) => stats.get(id)?.candidateType,
              );
              requireValue(!types.includes("relay"));
            }
          });
        }
        if (this.closed) return;
        this.up = true;
        this.candidates = [];
        clearTimeout(this.timeout);
        await opened();
      } catch (err) {
        this.end(err.message === "closed" ? "expired" : "offline");
      }
    };
    c.onopen = connected;
    if (c.readyState === "open") await connected();
  }
  async startChecks() {
    if (this.started || this.up || this.closed) return;
    this.started = true;
    const candidates = this.candidates;
    this.candidates = [];
    let accepted = 0;
    for (const candidate of candidates) {
      if (this.closed || this.up) return;
      try {
        await this.pc.addIceCandidate(candidate);
        accepted++;
      } catch {
        /* One unsupported IP family must not discard the others. */
      }
    }
    if (!accepted && !this.closed && !this.up) this.end("candidates");
  }
  request(op, data = {}) {
    return new Promise((resolve, reject) => {
      if (this.closed || this.channel?.readyState !== "open") {
        reject(new Error("offline"));
        return;
      }
      const id = ++this.number;
      const message = JSON.stringify({ id, body: { ...data, op } });
      if (encoder.encode(message).length > 49152) {
        reject(new Error("size"));
        return;
      }
      if (this.pending.size >= 8) {
        reject(new Error("busy"));
        return;
      }
      this.leaving = op === "leave";
      const timer = setTimeout(
        () => {
          this.pending.delete(id);
          reject(new Error("offline"));
        },
        op === "start" ? 90000 : 15000,
      );
      this.pending.set(id, {
        resolve: (info) => {
          clearTimeout(timer);
          resolve(info);
        },
        reject: (error) => {
          clearTimeout(timer);
          reject(error);
        },
      });
      try {
        this.channel.send(message);
      } catch {
        this.pending.delete(id);
        clearTimeout(timer);
        reject(new Error("offline"));
      }
    });
  }
}
