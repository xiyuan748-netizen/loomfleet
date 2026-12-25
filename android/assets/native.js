// Only local APK assets use this interface. Nothing is fetched by the WebView.
import { Link, answer } from "./transport.js";
import { t } from "./ui.js";

const server = "stun:stun.cloudflare.com:3478";
export function available(offer) {
  return Boolean(
    window.Handset?.nativeReady?.() &&
    (!offer ||
      (!offer.local && (offer.stun === server || Boolean(offer.relay)))),
  );
}

function randomID() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}

function mappings(sdp) {
  const families = new Set();
  for (const line of sdp.split(/\r?\n/)) {
    if (!line.startsWith("a=candidate:")) continue;
    const values = line.split(/\s+/);
    if (values[7] === "srflx")
      families.add(values[4].includes(":") ? "IPv6" : "IPv4");
  }
  return [...families].sort();
}

export class NativeLink extends Link {
  constructor(lost) {
    super(lost);
    this.identity = randomID();
    // Never match a delayed response from a previous app instance.
    this.number = crypto.getRandomValues(new Uint32Array(1))[0] & 0x3fffffff;
    this.network = window.Handset.network();
    this.generation = window.Handset.networkGeneration();
    this.checkNetworkAfter = 0;
  }

  suspend() {
    if (this.closed || !this.up || this.recovering) return;
    this.recovering = true;
    if (this.relay) {
      for (const call of this.pending.values())
        call.reject(new Error("offline"));
      this.pending.clear();
    }
    const warning = document.createElement("aside");
    this.warning = warning;
    warning.id = "network-pause";
    warning.setAttribute("role", "status");
    document.body.classList.add("reconnecting");
    document.body.append(warning);
    const start = Date.now();
    const show = () => {
      if (this.remembered) {
        warning.textContent =
          this.generation === 0
            ? t(
                "Offline · showing the last update. Reconnects automatically.",
                "暂时离线 · 显示上次数据，联网后自动恢复",
              )
            : t(
                "Reconnecting · submitted tasks keep running",
                "正在重新连接 · 已提交的任务继续运行",
              );
        return;
      }
      const left = Math.max(0, 120 - Math.floor((Date.now() - start) / 1000));
      warning.textContent =
        t(
          "Offline · showing the last update. Reconnecting…",
          "网络中断 · 显示上次数据，正在重连…",
        ) +
        " " +
        left +
        " s";
      if (!left) this.end("offline");
    };
    show();
    this.countdown = setInterval(show, 1000);
  }

  clearWarning() {
    clearInterval(this.countdown);
    if (this.warning) document.body.classList.remove("reconnecting");
    this.warning?.remove();
    this.warning = null;
    this.recovering = false;
  }

  observeNetwork() {
    if (
      (!this.up && !(this.relay && this.started)) ||
      Date.now() < this.checkNetworkAfter
    )
      return;
    this.checkNetworkAfter = Date.now() + 450;
    const stamp = window.Handset.networkGeneration();
    if (stamp < 0 || this.generation === stamp) return;
    const was = this.generation;
    this.generation = stamp;
    this.network = window.Handset.network();
    this.suspend();
    if (!this.up && this.resuming)
      this.progress(stamp === 0 ? "relay_offline" : "relay_dial");
    if (was !== undefined && (stamp !== 0 || this.relay)) {
      this.call("rebind");
      if (!this.relay && this.up) this.reloadBoard?.();
    }
  }

  async request(op, data = {}) {
    // Never replay a mutation. Only refresh the board after a route change.
    if (this.recovering && op !== "board" && op !== "leave")
      throw new Error("offline");
    const generation = this.generation;
    if (this.recovering && generation === 0 && op === "board")
      throw new Error("offline");
    const result = await super.request(op, data);
    if (
      op === "board" &&
      generation === this.generation &&
      generation !== 0 &&
      (result?.paired === true || result?.code)
    )
      this.clearWarning();
    return result;
  }

  progress(stage) {
    this.stage = stage;
    const labels = {
      relay_offline: t(
        "Offline. Waiting for a network…",
        "暂时离线，联网后会自动恢复…",
      ),
      relay_dial: t("Contacting the relay", "正在连接加密中转"),
      relay_route: t(
        "No route to the relay. Retrying",
        "手机暂时无法到达中转，正在重试",
      ),
      relay_dns: t(
        "Relay DNS lookup failed. Retrying",
        "中转域名解析失败，正在重试",
      ),
      relay_cert: t(
        "Checking the relay’s HTTPS certificate again",
        "未能验证中转站点证书，正在重试",
      ),
      relay_upgrade: this.resuming
        ? t(
            "Waiting for the hub. Retrying automatically",
            "暂时未连上总控，正在自动重试",
          )
        : t(
            "Retrying the WebSocket connection",
            "未能建立 WebSocket，正在重试",
          ),
      relay_wait: t(
        "Relay reached. Waiting for the computer",
        "手机已连上中转，等待电脑接入",
      ),
      relay_tls: t("Verifying both devices", "正在验证手机和电脑的身份"),
      checking: t(
        "Waiting for a verified hub check",
        "等待电脑发来的有效连接检查",
      ),
      inbound: t(
        "Hub check received. Checking the return path",
        "已收到电脑检查，正在验证回程",
      ),
      dtls: t(
        "Path verified. Securing the connection",
        "网络路径已打通，正在加密握手",
      ),
      data: t(
        "Encryption verified. Opening the channel",
        "已完成加密握手，正在打开数据通道",
      ),
    };
    const label = document.querySelector("#connection-stage");
    if (label && labels[stage]) {
      label.textContent =
        this.resuming && this.generation === 0
          ? labels.relay_offline
          : labels[stage];
    }
    if (stage === "interrupted") this.suspend();
    if (stage === "open" && this.recovering) this.reloadBoard?.();
  }

  call(action, data = {}) {
    const result = JSON.parse(
      window.Handset.direct(
        JSON.stringify({ id: this.identity, action, ...data }),
      ),
    );
    if (!result || result.kind === "error") {
      if (result?.report) this.report = result.report;
      throw new Error(result?.reason || "engine");
    }
    return result;
  }

  end(reason) {
    if (this.closed) return;
    clearTimeout(this.tick);
    clearTimeout(this.preparing);
    this.clearWarning();
    try {
      this.call("close");
    } catch {
      /* Activity may already be closed. */
    }
    this.waiter?.reject(new Error(reason || "closed"));
    this.waiter = null;
    if (reason === "revoked" && this.leaving) reason = "left";
    if (
      reason === "relay_timeout" &&
      [
        "relay_dial",
        "relay_dns",
        "relay_route",
        "relay_cert",
        "relay_upgrade",
        "relay_wait",
        "relay_tls",
      ].includes(this.stage)
    )
      reason = this.stage;
    if (reason === "timeout") {
      if (["dtls", "data", "inbound"].includes(this.stage)) reason = this.stage;
      else if (this.missingMapping) reason = "mapping";
      else if (this.disjoint) reason = "families";
      else if (!this.hostMissing && this.report) reason = "unreachable";
    }
    super.end(reason);
  }

  begin(offer) {
    return new Promise((resolve, reject) => {
      this.waiter = { resolve, reject };
      this.preparing = setTimeout(() => this.end("engine"), 16500);
      this.call(offer ? "begin" : "probe", offer ? { offer } : {});
      this.pump();
    });
  }

  resume(opened) {
    this.resuming = true;
    this.relay = true;
    this.remembered = true;
    this.opened = opened;
    try {
      this.call("resume");
      this.pump();
    } catch (e) {
      this.end(e.message);
    }
  }

  async probe() {
    try {
      await this.begin();
      return this.report;
    } finally {
      this.end();
    }
  }

  async prepare(offer, opened) {
    this.timeout = setTimeout(
      () => this.end("expired"),
      Math.max(1, offer.expires * 1000 - Date.now()),
    );
    this.relay = Boolean(offer.relay);
    if (this.relay) {
      this.opened = opened;
      const cert = await this.begin(offer);
      return answer(offer.ref, "", cert);
    }
    this.hubFamilies = mappings(offer.sdp);
    this.hostMissing = this.hubFamilies.length === 0;
    this.opened = opened;
    const sdp = await this.begin(offer);
    const phoneFamilies = mappings(sdp);
    this.missingMapping = phoneFamilies.length === 0;
    this.disjoint =
      !this.hostMissing &&
      !this.missingMapping &&
      !this.hubFamilies.some((f) => phoneFamilies.includes(f));
    return answer(offer.ref, sdp);
  }

  async startChecks() {
    if (this.started || this.up || this.closed) return;
    this.started = true;
    try {
      this.call("start");
    } catch (e) {
      this.end(e.message);
    }
  }

  pump() {
    this.tick = null;
    if (this.closed) return;
    try {
      this.observeNetwork();
      for (let i = 0; i < 12 && !this.closed; i++) {
        const e = this.call("poll");
        if (e.kind === "idle") {
          const ms = this.pending.size ? 24 : this.up ? 180 : 85;
          this.tick = setTimeout(() => this.pump(), ms);
          return;
        }
        switch (e.kind) {
          case "resuming":
            if (!this.resuming) throw new Error("invalid");
            this.started = true;
            break;
          case "remembered":
            this.remembered = true;
            break;
          case "not_saved":
            this.storageFailed = true;
            break;
          case "tested":
          case "ready": {
            if (!this.waiter || (this.relay ? !e.cert : !e.report))
              throw new Error("invalid");
            clearTimeout(this.preparing);
            this.report = e.report;
            this.device = e.public;
            this.waiter.resolve(this.relay ? e.cert : e.sdp);
            this.waiter = null;
            if (e.kind === "tested") return;
            break;
          }
          case "open": {
            const channel = {
              label: "loomfleet-phone-v1",
              ordered: true,
              readyState: "open",
              send: (packet) => {
                this.call("send", { packet });
                if (this.tick) {
                  clearTimeout(this.tick);
                  this.tick = setTimeout(() => this.pump(), 15);
                }
              },
              close() {
                this.readyState = "closed";
              },
            };
            // The native side checks the selected pair before this event.
            void this.attach(channel, this.opened, null);
            break;
          }
          case "progress":
            this.progress(e.reason);
            break;
          case "chunk":
            this.channel.onmessage({
              data: Uint8Array.from(atob(e.data), (b) => b.charCodeAt(0))
                .buffer,
            });
            break;
          case "finish":
            this.channel.onmessage({ data: "." });
            break;
          default:
            throw new Error("invalid");
        }
      }
      if (!this.closed) this.tick = setTimeout(() => this.pump(), 0);
    } catch (e) {
      this.end(e.message || "engine");
    }
  }
}
