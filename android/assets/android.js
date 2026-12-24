import { $, h, icon, hint, t, zh } from "./ui.js";
import { Link, invitation } from "./transport.js";

const root = $("#content");
const header = $("#bar");
let link = null;
let current = "";
let timer = 0;
let switching = false;
let pending = "";
const qricon = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" width="22" height="22" aria-hidden="true"><path d="M3 9V4h5M16 4h5v5M3 15v5h5M16 20h5v-5M2 12h20"/><path d="M8 9V7h2v2M14 9V7h2v2M8 15v2h2v-2M14 17h2v-2"/></svg>`;
const errors = {
  waiting: t(
    "Connection ended before the phone was ready. Create a fresh invitation and confirm on both screens.",
    "手机尚未确认，连接已结束。请重新生成邀请，电脑开始直连后立刻在手机确认。",
  ),
  candidates: t(
    "No usable hub addresses. Create a new invitation.",
    "手机未能载入电脑的直连地址，请重新生成邀请。",
  ),
  mapping: t(
    "Connection failed. No mapped address was found on this phone. Check mobile data and STUN availability.",
    "直连失败。手机未获取到公网映射地址，请检查移动数据和 STUN 可用性。",
  ),
  invalid: t(
    "Use the full Android invitation from your hub.",
    "请使用电脑总控生成的完整安卓直连邀请。",
  ),
  expired: t(
    "The invitation has expired. Check both clocks and create another.",
    "邀请已过期，请核对两端时间后在总控重新生成。",
  ),
  timeout: t(
    "No direct path. Try a network you control or an approved private route. No relay was used.",
    "没有找到直连路径。可换到自己管理的网络或获准的专网再试。未启用中转。",
  ),
  offline: t(
    "Connection lost. Check task history on your computer before submitting again.",
    "连接中断。重新派单前，请在总控检查任务记录，避免重复提交。",
  ),
  revoked: t(
    "Connection ended. Tasks already sent can keep running.",
    "连接已结束，已提交的任务可继续执行。",
  ),
  left: t("Phone disconnected.", "手机已断开。"),
  camera: t(
    "No code scanned. You can paste the invitation instead.",
    "未扫描到邀请，可以粘贴电脑上的邀请。",
  ),
  unsupported: t(
    "This device needs a newer Android System WebView with WebRTC.",
    "请更新支持 WebRTC 的 Android System WebView。",
  ),
  service: t(
    "Could not reach your pairing service. Check its address, certificate and access from this network.",
    "自建配对服务无法连接，请检查地址、证书和网络。",
  ),
};
const action = (label, id, style = "", symbol = "") =>
  `<button id="${id}" type="button" class="btn ${style}">${symbol}${h(label)}</button>`;
const banner = `<div class="mesh-art" aria-hidden="true">
  <svg viewBox="0 0 300 152" fill="none" width="300" height="152">
    <defs><linearGradient id="paint" x1="0" y1="0" x2="1" y2="1">
      <stop stop-color="#6660ef"/><stop offset="1" stop-color="#4338ca"/></linearGradient>
      <pattern id="dots" width="13" height="13" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1.1" fill="currentColor" opacity=".17"/></pattern></defs>
    <rect x="10" y="6" width="280" height="140" fill="url(#dots)" rx="62" />
    <g stroke="currentColor" stroke-width="1.7" stroke-linecap="round">
      <path d="M62 78 H180 Q194 78 194 64 V47 Q194 33 207 33 H244 M177 78 H205 M194 78 V105 Q194 119 208 119 H244" stroke-dasharray="4 6" opacity=".65"/>
      <circle cx="87" cy="78" r="5" fill="currentColor"/><circle cx="194" cy="78" r="5" fill="currentColor"/>
      <circle cx="140" cy="78" r="57" stroke-opacity=".12"/><circle cx="140" cy="78" r="46" stroke-opacity=".19"/>
      <rect x="21" y="40" width="45" height="76" rx="10" class="face"/>
      <path d="M37 48 H50M39 108 H48" stroke-width="2.6"/><rect x="28" y="56" width="31" height="44" rx="4" class="pane" stroke="none"/>
      <path d="M36 79l5 5 10-12" stroke-width="3" stroke-linejoin="round"/>
      <rect x="105" y="43" width="70" height="70" rx="21" fill="url(#paint)" stroke="none"/>
      <path d="M131 92 L151 72M138 67 L126 79M144 92 L155 81" stroke="#fff" stroke-width="6"/>
      <g class="face"><rect x="227" y="15" width="49" height="31" rx="6"/><rect x="211" y="60" width="49" height="31" rx="6"/><rect x="227" y="103" width="49" height="31" rx="6"/></g>
      <path d="M251 46v6m-9 0h18M235 91v5m-9 0h18M251 134v5m-9 0h18" />
      <g fill="#039476" stroke="none"><circle cx="267" cy="24" r="3.5"/><circle cx="251" cy="69" r="3.5"/><circle cx="267" cy="112" r="3.5"/></g>
    </g>
  </svg></div>`;

function page(name, html) {
  current = name;
  clearInterval(timer);
  header.innerHTML = `<div class="phone-brand"><img width="32" height="32" src="/mark.svg" alt="">Loomfleet</div>${name === "start" ? action(zh ? "EN" : "中文", "language", "ghost lang") : action(t("Cancel", "取消"), "stop", "ghost")}`;
  root.setAttribute("aria-busy", "false");
  root.innerHTML = `<section class="android-page">${html}</section>`;
  if ($("#language"))
    $("#language").onclick = () => {
      localStorage.setItem("lang", zh ? "en" : "zh");
      location.replace("/");
    };
  if ($("#stop")) $("#stop").onclick = () => home();
  window.scrollTo(0, 0);
}
function home(reason = "") {
  link?.end();
  link = null;
  pending = "";
  page(
    "start",
    `${banner}
  <div class="copy-intro"><div class="direct-tag">${icon("lock", 14)} ${t("Direct connection", "点对点直连")}</div>
  <h1>${t("Your team, on hand", "把电脑团队装进口袋")}</h1>
  <p>${t("Send tasks and check results here. Your Agents run on your computers.", "手机上派单、看结果，电脑运行 Agent。")}</p></div>
  ${reason ? hint(errors[reason] || errors.invalid, reason === "left" ? "info" : "warn") : ""}
  <div class="instructions"><h2>${t("On the hub computer", "先在总控电脑操作")}</h2>
  <p>${t("Choose Overview → Phone control → Android direct. Keep the pairing window open.", "打开「工作台 → 手机控制 → 安卓直连」，保持配对窗口开启。")}</p></div>
  ${action(t("Scan invitation", "扫描电脑邀请"), "scan", "primary", qricon)}
  ${action(t("Paste invitation", "粘贴邀请"), "paste", "", icon("copy"))}
  <div class="small-note">${t("Only connect to your own hub. No VPN profile or model account is required.", "仅连接自己的总控。无需 VPN 配置或模型账号。")}</div>
  <button type="button" id="notices" class="legal">${t("About & licenses", "关于与开源许可")} · 0.5.2</button>`,
  );
  $("#scan").onclick = () =>
    window.Handset?.scan ? window.Handset.scan() : paste();
  $("#paste").onclick = paste;
  $("#notices").onclick = () => {
    page(
      "legal",
      `<h1>${t("About Loomfleet", "关于 Loomfleet")}</h1><p>${t("Android preview · 0.5.2", "安卓预览版 · 0.5.2")}</p><pre class="license-body"></pre>`,
    );
    $(".license-body").textContent =
      window.loomfleetNotices || "Loomfleet · MIT";
  };
}
function paste() {
  page(
    "paste",
    `<h1>${t("Paste invitation", "粘贴邀请")}</h1>
  <p>${t("Use the invitation beginning LF1. from your hub. Keep it private.", "粘贴总控生成的邀请，以 LF1. 开头。请勿公开分享。")}</p>
  <label for="invite">${t("Android invitation", "安卓直连邀请")}</label>
  <textarea id="invite" rows="6" maxlength="32768" autocapitalize="off" autocomplete="off" spellcheck="false" placeholder="LF1.…"></textarea>
  ${action(t("Continue", "继续"), "continue", "primary", icon("arrow"))}`,
  );
  $("#continue").onclick = () => read($("#invite").value.trim());
  $("#invite").focus();
}
async function read(value) {
  if (!value) return home("camera");
  if (
    !window.RTCPeerConnection ||
    !window.DecompressionStream ||
    !window.CompressionStream
  )
    return home("unsupported");
  try {
    const offer = await invitation(value);
    const discovery = offer.stun
      ? h(offer.stun)
      : t("No address discovery server", "未配置地址发现服务");
    page(
      "review",
      `${banner}<h1>${t("Connect to this hub?", "连接这台总控？")}</h1>
    <p>${t("Compare this invitation ID with the one on the computer. Continue only on an authorized network.", "核对电脑上的邀请编号。请仅在获准的网络上继续。")}</p>
    <div class="instructions"><b>${t("Invitation ID", "邀请编号")}</b>
    <code class="ref">${h(offer.ref.slice(0, 8).toUpperCase())}</code>
    <small>${discovery}</small></div>
    <p>${t("The two devices exchange network addresses to try a direct connection. You still approve access on the computer.", "双方会交换网络地址以尝试直连。连接成功后，仍需在电脑上确认权限。")}</p>
    ${action(t("Try direct connection", "尝试直连"), "proceed", "primary", icon("link"))}`,
    );
    $("#proceed").onclick = () => prepare(offer);
  } catch (e) {
    home(e.message === "expired" ? "expired" : "invalid");
  }
}
async function prepare(offer) {
  page(
    "wait",
    `${banner}<h1>${t("Preparing a connection", "正在准备直连")}</h1>
    <div class="busy-link" role="status"><span class="spinner"></span>${t("Checking available network addresses…", "正在检查可用网络地址…")}</div>`,
  );
  const session = new Link((reason) => {
    if (session !== link) return;
    if (switching) {
      sessionStorage.setItem("direct-reason", reason);
      location.replace("/");
    } else home(reason);
  });
  link = session;
  try {
    const code = await session.prepare(offer, async () => {
      if (link !== session) return;
      clearInterval(timer);
      pending = "";
      const pairing = await session.request("pair", {
        name: t("My Android", "我的安卓手机"),
      });
      if (!pairing?.code || link !== session) throw new Error("closed");
      switching = true;
      window.loomfleetDirect = session;
      await import("./phone.js");
    });
    if (link !== session || switching) return;
    pending = code;
    const qr = window.Handset?.qr?.(code);
    page(
      "answer",
      `<h1>${t("Return the response", "把回执交给电脑")}</h1>
     <p>${t("Scan or paste this response on the hub. Choose Connect there, then tap below if still waiting.", "电脑扫码或粘贴回执，点「开始直连」。若仍在等待，立即点下方按钮。")}</p>
     ${qr ? `<img class="reply-qr" alt="${t("Connection response", "连接回执")}" src="${h(qr)}">` : ""}
     <div class="busy-link"><i class="pulse-dot"></i><span id="remaining"></span></div>
     ${action(t("Hub started · Connect", "电脑已开始，立即连接"), "start-checks", "primary", icon("link"))}
     ${session.missingMapping ? hint(t("Phone: no mapped STUN address", "手机未获取到 STUN 映射地址"), "warn") : ""}
     ${session.hostMissing ? hint(t("Hub: no mapped STUN address", "电脑未获取到 STUN 映射地址"), "warn") : ""}
     ${action(t("Copy response", "复制回执"), "copy-answer", "", icon("copy"))}
     <details><summary>${t("Show response text", "显示回执文本")}</summary><textarea aria-label="${t("Response", "回执")}" rows="4" readonly id="answer-text"></textarea></details>
     <div class="small-note">${t("Use a private channel. This response expires with the invitation.", "请通过可信渠道传递，回执随本次邀请一起过期。")}</div>`,
    );
    $("#answer-text").value = pending;
    $("#start-checks").onclick = async () => {
      if (switching || link !== session || session.up) return;
      pending = "";
      page(
        "connecting",
        `${banner}<h1>${t("Checking the direct path", "正在尝试直连")}</h1>
        <p role="status">${t("Keep both screens open. Connection checks retry automatically. No relay is used.", "请保持两端页面打开。连接检查会自动重试，不使用中转。")}</p>
        <div class="instructions"><b>${t("Address discovery", "地址发现")}</b>
        <p>${!offer.stun ? t("STUN not configured", "未配置 STUN") : t("Hub", "电脑") + " · " + (session.hostMissing ? t("No mapping", "无映射") : t("Mapped", "已获取映射")) + " / " + t("Phone", "手机") + " · " + (session.missingMapping ? t("No mapping", "无映射") : t("Mapped", "已获取映射"))}</p></div>`,
      );
      await session.startChecks();
    };
    $("#copy-answer").onclick = async () => {
      if (window.Handset?.copy) window.Handset.copy(pending);
      else await navigator.clipboard.writeText(pending);
      $("#copy-answer").textContent = t("Copied", "已复制");
    };
    function tick() {
      if (!$("#remaining")) return;
      const left = Math.max(0, Math.ceil(offer.expires - Date.now() / 1000));
      $("#remaining").textContent =
        t("Waiting for hub", "等待电脑连接") + " · " + left + " s";
    }
    tick();
    timer = setInterval(tick, 1000);
  } catch (e) {
    if (link === session)
      session.end(e.message === "timeout" ? "timeout" : "offline");
  }
}
window.loomScan = (text) => {
  if (current === "start") read(text);
};
window.loomBack = () => {
  if (!switching) {
    if (current !== "start") {
      home();
      return true;
    }
    return false;
  }
  if ($("#choice").open) {
    $("#choice").close("no");
    return true;
  }
  const back = $("#bar [data-do=back]");
  if (back) {
    back.click();
    return true;
  }
  if ($("#tabs [data-do=devices][aria-current=page]")) {
    $("#tabs [data-do=home]").click();
    return true;
  }
  return false;
};
const reason = sessionStorage.getItem("direct-reason");
sessionStorage.removeItem("direct-reason");
home(reason || "");
