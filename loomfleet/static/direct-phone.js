// Two offline codes replace a signaling service. Permissions still belong to
// the desktop operator and are confirmed after the direct channel is open.
import {
  $,
  button,
  confirmDialog,
  field,
  h,
  hint,
  icon,
  notify,
  on,
  t,
  zh,
} from "./common.js";

let scanner;
const answerPattern = /^LFA1\.[A-Za-z0-9_-]+$/;

function route(cfg) {
  if (cfg.local)
    return t(
      "Loopback test only. This hub will not contact a network.",
      "总控仅允许本机测试，不会连接外部网络。",
    );
  if (cfg.stun)
    return (
      t("STUN address discovery", "使用 STUN 查询网络映射") + " · " + cfg.stun
    );
  return t(
    "No STUN server set. Across networks, you’ll usually need reachable IPv6 or a STUN server you operate.",
    "未配置 STUN。跨网通常需要可达的 IPv6，或你自己管理的 STUN 服务。",
  );
}
export function directIntro(cfg) {
  if (!cfg?.available)
    return `<details><summary>${t("Android direct", "安卓直连")}</summary><p>${cfg?.invalid ? t("Check LOOM_MOBILE_STUN. Use one approved stun:host:port address.", "请检查 LOOM_MOBILE_STUN，使用一个已获准的 stun:主机:端口 地址。") : t("Use the matching desktop package or add the loomfleet-peer helper. See the phone guide.", "请使用配套的桌面版或按手机指南安装 loomfleet-peer 组件。")}</p></details>`;
  const relay = cfg.relay_host
    ? `<section class="direct-intro">
    <div class="between"><h3>${t("Android over mobile data", "安卓 · 手机流量")}</h3><span class="tag">Cloudflare</span></div>
    <p>${t("Trust your Android phone once to reconnect across Wi-Fi and mobile data.", "信任这部安卓手机后，切换 Wi‑Fi、移动数据或重新打开应用时自动连接。")}</p>
    <small>${h(cfg.relay_host)} · TLS 1.3</small>
    ${button(t("Encrypted relay", "Cloudflare 加密连接"), "phone-relay", "lock", "primary")}
    </section>`
    : "";
  return `${relay}<section class="direct-intro">
    <div class="between"><h3>${t("Loomfleet for Android", "Loomfleet 安卓版")}</h3><span class="tag">WebRTC</span></div>
    <p>${t("Exchange two QR codes to try a direct connection, even on mobile data. No relay or VPN.", "互扫两个二维码，用手机流量也能尝试直连。无需 VPN，不走中转。")}</p>
    <small>${h(route(cfg))}</small>
    ${button(t("Android direct", "安卓直连"), "phone-direct", "link", cfg.relay_host ? "" : "primary")}
    </section>`;
}
export async function confirmDirect(cfg) {
  return confirmDialog(
    t("Create a 3-minute invitation?", "创建 3 分钟直连邀请？"),
    t(
      "Use only on networks where you have permission. Your hub and phone exchange addresses. Keep both codes private. ",
      "请仅在获准的网络使用。手机和总控将交换网络地址，请妥善保管邀请码和回执。",
    ) + route(cfg),
    t("Create invitation", "生成邀请"),
  );
}
export const awaitingLink = (s) =>
  s.direct && s.window && (s.phase !== "connected" || !s.pending);
export const directLost = t(
  "No direct path or the connection closed. Check both networks and start again. No relay was used.",
  "直连失败或已断开。请检查两端的网络后重新配对，未使用中转。",
);
export function checkProgress(stage, ended = false) {
  const notes = {
    relay_dial: ended
      ? t(
          "Could not reach the relay. Check DNS and HTTPS on this computer.",
          "电脑未连上中转，请检查域名解析和 HTTPS 连接。",
        )
      : t("Contacting Cloudflare", "正在连接 Cloudflare"),
    relay_route: ended
      ? t(
          "No route to the relay on this computer.",
          "电脑当前网络无法到达中转。",
        )
      : t("No route to the relay. Retrying", "电脑暂时无法到达中转，正在重试"),
    relay_dns: ended
      ? t(
          "This computer could not resolve the relay hostname.",
          "电脑无法解析中转域名。",
        )
      : t("DNS lookup failed. Retrying", "中转域名解析失败，正在重试"),
    relay_cert: t(
      "This computer could not verify the relay HTTPS certificate.",
      "电脑未能验证中转站点证书。",
    ),
    relay_upgrade: t(
      "The relay did not accept the WebSocket connection.",
      "中转未接受 WebSocket 连接。",
    ),
    relay_wait: ended
      ? t(
          "The hub reached the relay but no phone joined.",
          "电脑已连上中转，未等到手机接入。",
        )
      : t(
          "Relay reached. Waiting for the phone",
          "电脑已连上中转，正在等待手机",
        ),
    relay_tls: ended
      ? t(
          "The two device certificates could not be verified. Pair again.",
          "两端未完成证书验证，请重新配对。",
        )
      : t("Verifying both devices", "正在验证手机和电脑的身份"),
    checking: ended
      ? t(
          "No authenticated check reached this hub. The two networks may not allow a direct path.",
          "电脑没有收到手机的有效连接检查。两端网络可能没有可用的直连路径。",
        )
      : t(
          "Waiting for a verified check from the phone",
          "等待手机发来的有效连接检查",
        ),
    inbound: ended
      ? t(
          "Phone checks arrived. A working return path was not confirmed.",
          "电脑已收到手机检查，但回程未验证成功。",
        )
      : t(
          "Phone reached the hub. Checking the return path",
          "已收到手机检查，正在验证回程",
        ),
    dtls: ended
      ? t(
          "The network path worked. An encrypted channel could not be confirmed.",
          "网络路径已打通，加密握手未完成。",
        )
      : t(
          "Network path verified. Securing the connection",
          "网络路径已打通，正在加密握手",
        ),
    data: ended
      ? t(
          "The encrypted connection worked. The data channel did not open.",
          "加密握手已完成，数据通道未能打开。",
        )
      : t(
          "Encryption verified. Opening data channel",
          "加密已验证，正在打开数据通道",
        ),
    changed: t(
      "This hub's mapped address changed. Generate a new invitation.",
      "电脑映射已变化，请重新生成邀请。",
    ),
    interrupted: t(
      "Network interrupted. Waiting for the approved phone to reconnect.",
      "网络暂时中断，正在等已授权的手机恢复连接。",
    ),
    open: t("Encrypted channel connected", "加密通道已建立"),
  };
  return notes[stage] || t("Checking the direct path", "正在尝试直连");
}
export function connectionNote(s) {
  if (s.via === "cloudflare") return "Cloudflare · " + s.relay_host;
  if (!s.stun)
    return t(
      "No STUN configured. Private addresses alone rarely work across networks.",
      "未配置 STUN，跨网通常无法仅靠内网地址连接。",
    );
  const mapped = t("Mapped", "有映射"),
    missing = t("No mapped address", "无映射");
  return (
    t("Hub", "电脑") +
    " · " +
    (s.reflexive ? mapped : missing) +
    " / " +
    t("Phone", "手机") +
    " · " +
    (s.phone_mapped ? mapped : missing)
  );
}
export function routeSummary(s) {
  if (s.via === "cloudflare")
    return `<p class="direct-path">${icon("lock", 16)} <span>${t("End-to-end encrypted", "端到端加密")} · TLS 1.3 · Cloudflare<br>${h(s.relay_host)}</span></p>`;
  const { local, remote } = s.path;
  return `<p class="direct-path">${icon("lock", 16)} <span>${t("Direct · no relay", "已直连 · 无中转")} · WebRTC${local && remote ? ` · ${h(local)} ↔ ${h(remote)}` : ""}</span></p>`;
}
export function linkWizard(s, clock) {
  const relay = s.via === "cloudflare";
  const badge = `<span id="phone-clock" class="tag">${clock}</span>`;
  if (s.phase !== "offer")
    return `<div class="direct-wait" role="status">
    <div class="between"><h3>${t("Connecting to Android", "正在连接安卓手机")}</h3>${badge}</div>
    <div class="phone-intro"><span class="spinner"></span><p>${t("If still waiting, tap “Hub started · Connect” on Android now. Keep both screens open for the 8-digit code.", "若手机仍在等待，请立即点手机上的「电脑已开始，立即连接」。请保持两端页面打开，等待 8 位配对码。")}</p></div>
    <p>${h(connectionNote(s))}</p>
    <small id="direct-progress">${relay ? h(checkProgress(s.stage)) : t("Checking paths · automatic retries · no relay", "正在检查路径 · 自动重试 · 无中转")}</small></div>`;
  const step1 = t("1 · Scan with Loomfleet", "1 · 用安卓客户端扫码");
  const ref = `<span class="direct-ref">${h(s.reference)}</span>`;
  return `<div class="direct-wizard">
    <div class="between"><h3>${step1}</h3>${badge}</div>
    <div class="phone-pair">
    ${s.qr ? `<div class="phone-qr"><img width="268" height="268" src="${h(s.qr)}" alt="${t("Android invitation QR code", "安卓邀请二维码")}"></div>` : ""}
    <div class="phone-scan"><b>${t("Invitation ID", "邀请编号")}</b>${ref}
    <p>${relay ? t("Check this ID and the relay hostname on your phone before continuing.", "请核对手机上的邀请编号和中转地址，再点「使用加密连接」。") + " " + h(s.relay_host) : t("Match this ID on the phone, then choose Try direct connection.", "请核对手机上的邀请编号，再点「尝试直连」。")}</p>
    ${button(t("Copy invitation", "复制邀请"), "direct-copy", "copy")}
    ${s.stun && !s.reflexive ? hint(t("No mapped address from your STUN server. Cross-network access may fail.", "未从 STUN 获取到映射地址，跨网连接可能失败。"), "warn") : ""}
    <small>${t("Keep both codes private.", "请勿公开邀请或回执。")}</small>
    </div></div>
    <form id="return-direct">
    <div class="between"><h3>${t("2 · Return the phone’s response", "2 · 读取手机回执")}</h3>
    ${window.BroadcastChannel ? button(t("Scan response", "扫描回执"), "direct-scan", "scan", "small") : ""}</div>
    ${field(t("Or paste the response from Android", "也可粘贴安卓客户端显示的回执"), "direct-answer", `<textarea id="direct-answer" maxlength="32768" required autocomplete="off" spellcheck="false" autocapitalize="off" rows="2" placeholder="LFA1.…"></textarea>`)}
    <small id="scan-note" role="status"></small>
    </form></div>`;
}
export function approvalHeader(s, clock) {
  return `<div class="phone-scan">
    <div class="between"><h3>${t("3 · Authorize this phone", "3 · 确认手机权限")}</h3><span class="tag" id="phone-clock">${clock}</span></div>
    ${routeSummary(s)}
    ${field(t("8-digit code shown on your phone", "手机显示的 8 位配对码"), "phone-code", `<input id="phone-code" form="approve-phone" type="text" autocomplete="off" inputmode="numeric" pattern="[0-9]{8}" required maxlength="8" placeholder="00000000">`)}
    </div>`;
}
export function stopScanner() {
  scanner?.postMessage("cancel");
  scanner?.close();
  scanner = null;
}
export function checkAnswer() {
  const input = $("#direct-answer");
  const text = input.value.trim();
  if (!answerPattern.test(text) || text.length > 32768) {
    input.focus();
    throw new Error(
      t(
        "Use the full LFA1. response from Android.",
        "请粘贴以 LFA1. 开头的完整手机回执。",
      ),
    );
  }
  return text;
}
export function connectActions(s) {
  on("direct-copy", async () => {
    try {
      await navigator.clipboard.writeText(s.invitation);
      notify(
        t("Invitation copied. Keep it private.", "已复制，请妥善保管邀请。"),
      );
    } catch {
      const step = $("#return-direct");
      if (!step) return;
      if (!$("#direct-code"))
        step.insertAdjacentHTML(
          "beforebegin",
          field(
            t("Select and copy this invitation", "请选中并复制邀请"),
            "direct-code",
            `<textarea id="direct-code" readonly autocomplete="off" rows="2"></textarea>`,
          ),
        );
      $("#direct-code").value = s.invitation;
      $("#direct-code").select();
    }
  });
}
on("direct-scan", () => {
  stopScanner();
  const token = crypto.randomUUID();
  const target = $("#direct-answer");
  const note = $("#scan-note");
  const channel = new BroadcastChannel("loom-scan-" + token);
  scanner = channel;
  channel.onmessage = ({ data }) => {
    if (!target.isConnected || !$("#sheet").open || channel !== scanner) return;
    if (data === "ready") {
      note.textContent = t(
        "Use the scanner window to read the phone's response.",
        "请在扫码窗口读取手机回执。",
      );
      channel.postMessage("ready");
      return;
    }
    if (data === "cancelled") {
      note.textContent = "";
      stopScanner();
      return;
    }
    if (
      typeof data !== "string" ||
      data.length > 32768 ||
      !answerPattern.test(data)
    )
      return;
    target.value = data;
    note.textContent = t(
      "Response scanned. Choose Connect to continue.",
      "已读取回执，请点「开始直连」。",
    );
    target.focus();
    target.dispatchEvent(new Event("input"));
    channel.postMessage("received");
    channel.close();
    scanner = null;
  };
  note.textContent = t(
    "Allow this pop-up or paste the response.",
    "请允许打开扫码窗口，或直接粘贴回执。",
  );
  window.open(
    "/scan.html#" + (zh ? "zh-" : "en-") + token,
    "_blank",
    "noopener,noreferrer,width=560,height=710",
  );
});
