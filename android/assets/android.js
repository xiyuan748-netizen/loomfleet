import { $, h, icon, hint, t, zh } from "./ui.js";
import { Link, invitation } from "./transport.js";
import { NativeLink, available } from "./native.js";

const root = $("#content");
const header = $("#bar");
let link = null;
let current = "";
let timer = 0;
let switching = false;
let pending = "";
const qricon = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" width="22" height="22" aria-hidden="true"><path d="M3 9V4h5M16 4h5v5M3 15v5h5M16 20h5v-5M2 12h20"/><path d="M8 9V7h2v2M14 9V7h2v2M8 15v2h2v-2M14 17h2v-2"/></svg>`;
const errors = {
  unreadable: t(
    "Could not open the saved identity. Forget this computer and pair again.",
    "无法读取这台设备的身份。请先忘记这台电脑，再重新配对。",
  ),
  relay_dial: t(
    "Your phone could not reach the relay. Check your connection and DNS.",
    "手机未连上中转，请检查网络和域名解析。",
  ),
  relay_route: t(
    "Your current network has no route to the relay. Check connectivity.",
    "手机当前网络无法到达中转，请检查网络连接。",
  ),
  relay_dns: t(
    "Your phone could not resolve the relay hostname. Check connectivity before trying again.",
    "手机无法解析中转域名，网络恢复后请重试。",
  ),
  relay_cert: t(
    "The relay HTTPS certificate was not verified. Check the clock on your phone.",
    "手机未能验证中转站点证书，请检查系统时间。",
  ),
  relay_upgrade: t(
    "The relay did not accept the WebSocket connection. Use a new invitation on an approved network.",
    "中转未接受 WebSocket 连接，请在获准的网络重新生成邀请。",
  ),
  relay_wait: t(
    "Your phone reached the relay. The computer did not join in time.",
    "手机已连上中转，未等到电脑接入。请在电脑上读取回执并开始连接。",
  ),
  relay_tls: t(
    "Could not verify the device certificates. Use a new invitation.",
    "两端未完成证书验证，请重新生成邀请。",
  ),
  relay_timeout: t(
    "The relay timed out. Check both networks and try again.",
    "加密连接超时，请检查两端网络后重试。",
  ),
  inbound: t(
    "Hub checks arrived. The return path could not be verified.",
    "手机已收到电脑检查，但回程未验证成功。",
  ),
  dtls: t(
    "Network path verified. The encrypted handshake did not complete.",
    "网络路径已打通，但加密握手未完成。",
  ),
  data: t(
    "Encryption succeeded. The data channel did not open.",
    "已完成加密握手，但数据通道未能打开。",
  ),
  families: t(
    "The phone and hub obtained mappings for different IP versions. No direct path was confirmed.",
    "手机和电脑获取的映射属于不同的 IP 版本，本次未能直连。",
  ),
  unreachable: t(
    "Both devices obtained mappings, but direct checks did not succeed. Keep the same network while scanning or compare another permitted connection.",
    "两端都拿到了映射，但连接检查未通过。请保持扫码期间网络不变，也可以用另一个获准使用的网络对比。",
  ),
  engine: t(
    "The native connection could not start. Scan again and select WebView mode.",
    "原生连接未能启动，请重新扫码并选择 WebView 兼容模式。",
  ),
  changed: t(
    "The phone's mapping changed while you were pairing. Keep the same network and scan a new invitation.",
    "配对期间手机映射发生变化。请保持网络不变，扫描新邀请。",
  ),
  route: t(
    "No usable network route. Check this phone's network before pairing again.",
    "手机没有可用的网络路径，请先检测手机网络。",
  ),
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
const networkNames = {
  cell: t("Mobile data", "移动数据"),
  wifi: "Wi-Fi",
  vpn: "VPN",
  ethernet: t("Ethernet", "有线网络"),
  none: t("Offline", "未联网"),
  other: t("System default", "系统默认网络"),
};
const results = {
  mapped: t("Mapped", "已获取映射"),
  "no-dns": t("No address returned", "未解析到地址"),
  "no-route": t("No local route", "没有可用路由"),
  "no-reply": t("No valid STUN reply", "未收到有效的 STUN 回复"),
};
function summary(session) {
  const r = session?.report;
  if (!r) return "";
  const row = (name, result, good) =>
    `<div><dt>${h(name)}</dt><dd class="${good ? "good" : ""}">${h(result)}</dd></div>`;
  return `<div class="instructions" id="network-result" role="status"><h2>${t("Phone network", "手机网络")} · ${h(networkNames[session.network] || networkNames.other)}</h2>
  <dl class="paths">
    ${row("DNS", r.dns ? t("Resolved", "解析成功") : t("Lookup failed", "解析失败"), r.dns)}
    ${row("IPv4", results[r.v4], r.v4 === "mapped")}
    ${row("IPv6", results[r.v6], r.v6 === "mapped")}
    ${session.hubFamilies ? row(t("Hub mapping", "电脑映射"), session.hubFamilies.join(" / ") || t("None", "未获取"), !session.hostMissing) : ""}
  </dl>${session.disjoint ? `<p>${t("The mapped addresses use different IP versions. You can still try direct checks.", "两端映射的 IP 版本不同，仍可尝试直连。")}</p>` : ""}</div>`;
}

function diagnostic() {
  page(
    "diagnostic",
    `<h1>${t("Check this phone", "检测手机网络")}</h1>
    <p>${t("Use the network you plan to pair on. To test mobile data, turn off Wi-Fi first.", "请用准备连接总控的网络测试。测移动数据时，请先关掉 Wi-Fi。")}</p>
    <div class="instructions"><h2>${t("Address discovery only", "只测试地址发现")}</h2>
    <p>${t("Cloudflare STUN sees the source IP address and port. No invitation, task, code or access token is sent. This check closes its sockets when finished.", "Cloudflare STUN 会看到来源 IP 和端口。测试不发送邀请、任务、代码或令牌，测完即关闭测试端口。")}</p><small>stun.cloudflare.com · UDP 3478</small></div>
    ${action(t("Run check", "开始检测"), "run-check", "primary")}`,
  );
  $("#run-check").onclick = runCheck;
}

async function runCheck() {
  page(
    "checking",
    `<h1>${t("Checking this network", "正在检测当前网络")}</h1><div class="busy-link" role="status"><span class="spinner"></span>${t("Checking DNS and UDP for IPv4 and IPv6…", "正在检查 DNS、IPv4 和 IPv6 的 UDP 回复…")}</div>`,
  );
  const test = new NativeLink(() => {});
  link = test;
  try {
    const r = await test.probe();
    if (link !== test) return;
    link = null;
    const mapped = [r.v4, r.v6].includes("mapped");
    const tip =
      test.network === "none"
        ? t(
            "Connect to a network and test again.",
            "请先连接网络，再重新检测。",
          )
        : !r.dns
          ? t(
              "The phone could not resolve the STUN service. Check that this network is online and its DNS service is available.",
              "手机未能解析 STUN 服务地址。请确认当前网络可以联网，且 DNS 服务可用。",
            )
          : r.v4 === "mapped"
            ? t(
                "Now scan a fresh hub invitation. Pairing checks the actual direct path on a new port.",
                "现在可以扫描电脑上的新邀请。配对会重新获取映射，验证到电脑的实际路径。",
              )
            : r.v6 === "mapped"
              ? t(
                  "Only IPv6 returned a mapping. A hub with only IPv4 may be unreachable from this network.",
                  "只有 IPv6 获取了映射。若电脑只有 IPv4 映射，两端可能无法直连。",
                )
              : [r.v4, r.v6].includes("no-reply")
                ? t(
                    "The phone did not receive a usable reply. Try again on another permitted network to compare.",
                    "手机没有收到可用回复。可以换到另一个获准使用的网络复测。",
                  )
                : t(
                    "No usable route to the address discovery service. Check the active connection.",
                    "手机没有到地址发现服务的可用路由，请检查当前网络。",
                  );
    page(
      "result",
      `<h1>${mapped ? t("Phone mapping found", "手机已获取映射") : t("No phone mapping", "手机未获取映射")}</h1>
      ${summary(test)}
      <p>${tip}</p>
      ${action(t("Scan hub invitation", "扫描电脑邀请"), "scan-now", mapped ? "primary" : "")}
      ${action(t("Test again", "重新检测"), "recheck", mapped ? "" : "primary")}
      <div class="small-note">${t("This test does not contact the hub. No relay is used.", "此次测试不连接总控，不使用中转。")}</div>`,
    );
    $("#scan-now").onclick = () => {
      home();
      $("#scan").click();
    };
    $("#recheck").onclick = runCheck;
  } catch {
    if (link === test) home("engine");
  }
}

function home(reason = "") {
  const last = reason ? summary(link) : "";
  link?.end();
  link = null;
  pending = "";
  page(
    "start",
    `${banner}
  <div class="copy-intro"><div class="direct-tag">${icon("lock", 14)} ${t("End-to-end encrypted", "端到端加密")}</div>
  <h1>${t("Your team, on hand", "把电脑团队装进口袋")}</h1>
  <p>${t("Send tasks and check results here. Your Agents run on your computers.", "手机上派单、看结果，电脑运行 Agent。")}</p></div>
  ${reason ? hint(errors[reason] || errors.invalid, reason === "left" ? "info" : "warn") : ""}
  ${last}
  ${remembered() ? savedActions() : ""}
  <div class="instructions"><h2>${t("On the hub computer", "先在总控电脑操作")}</h2>
  <p>${t("In Phone control, choose Encrypted relay for mobile data or Android direct. Keep the invitation open.", "打开「工作台 → 手机控制」。手机流量选「Cloudflare 加密连接」，也可选「安卓直连」。保持配对窗口开启。")}</p></div>
  ${action(t("Scan invitation", "扫描电脑邀请"), "scan", "primary", qricon)}
  ${action(t("Paste invitation", "粘贴邀请"), "paste", "", icon("copy"))}
  ${available() ? action(t("Check phone network", "检测手机网络"), "diagnostic", "ghost", icon("link")) : ""}
  <div class="small-note">${t("Only connect to your own hub. No VPN profile or model account is required.", "仅连接自己的总控。无需 VPN 配置或模型账号。")}</div>
  <button type="button" id="notices" class="legal">${t("About & licenses", "关于与开源许可")} · 0.5.8</button>`,
  );
  bindSaved();
  $("#scan").onclick = () =>
    window.Handset?.scan ? window.Handset.scan() : paste();
  $("#paste").onclick = paste;
  if ($("#diagnostic")) $("#diagnostic").onclick = diagnostic;
  $("#notices").onclick = () => {
    page(
      "legal",
      `<h1>${t("About Loomfleet", "关于 Loomfleet")}</h1><p>${t("Android preview · 0.5.8", "安卓预览版 · 0.5.8")}</p><pre class="license-body"></pre>`,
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
    (!available() && !window.RTCPeerConnection) ||
    !window.DecompressionStream ||
    !window.CompressionStream
  )
    return home("unsupported");
  try {
    const offer = await invitation(value);
    if (!available(offer) && !window.RTCPeerConnection)
      return home("unsupported");
    if (offer.relay) {
      if (!available(offer)) return home("unsupported");
      page(
        "review",
        `${banner}<h1>${t("Use this encrypted relay?", "使用加密中转？")}</h1>
        <p>${t("Check the ID and hostname against your computer. Only proceed on an approved network.", "请核对电脑上的邀请编号和中转地址，仅在获准的网络继续。")}</p>
        <div class="instructions"><b>${t("Invitation ID", "邀请编号")}</b>
          <code class="ref">${h(offer.ref.slice(0, 8).toUpperCase())}</code>
          <small>${h(new URL(offer.relay.url).hostname)}</small></div>
        ${offer.remember ? `<p>${t("If you approve trust on the computer, this phone can sign in automatically until revoked or the project changes.", "电脑确认信任后，手机切换网络或重开应用会自动登录。撤销或切换项目后失效。")}</p>` : ""}
        <p>${t("Cloudflare sees endpoint addresses, connection duration and traffic size. Tasks stay encrypted between devices. Your computer approves access.", "Cloudflare 可看到两端地址、连接时长和流量大小。任务在手机和电脑之间端到端加密，权限仍由电脑确认。")}</p>
        ${action(t("Use encrypted relay", "使用加密连接"), "proceed", "primary", icon("lock"))}`,
      );
      $("#proceed").onclick = () => prepare(offer, true);
      return;
    }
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
    ${available(offer) && window.RTCPeerConnection ? `<details><summary>${t("Connection mode · Android", "连接方式 · 安卓原生")}</summary><label class="switch-engine"><input type="checkbox" id="compat"> ${t("Use WebView for this attempt", "本次使用 WebView 兼容模式")}</label></details>` : ""}
    ${action(t("Try direct connection", "尝试直连"), "proceed", "primary", icon("link"))}`,
    );
    $("#proceed").onclick = () =>
      prepare(offer, available(offer) && !$("#compat")?.checked);
  } catch (e) {
    home(e.message === "expired" ? "expired" : "invalid");
  }
}
async function prepare(offer, useNative) {
  page(
    "wait",
    `${banner}<h1>${t("Preparing a connection", "正在准备连接")}</h1>
    <div class="busy-link" role="status"><span class="spinner"></span>${offer.relay ? t("Creating a temporary device certificate…", "正在生成临时设备证书…") : t("Checking available network addresses…", "正在检查可用网络地址…")}</div>`,
  );
  const Engine = useNative ? NativeLink : Link;
  const session = new Engine((reason) => {
    if (session !== link) return;
    if (switching) {
      if ((reason === "revoked" || reason === "left") && session.remembered)
        window.Handset.forget();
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
        ...(offer.remember && session.device ? { device: session.device } : {}),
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
     <p>${offer.relay ? t("On the computer, scan or paste this response and choose Connect securely. Then tap the button below.", "电脑扫码或粘贴回执，点「开始加密连接」，再点下方按钮。") : t("Scan or paste this response on the hub. Choose Connect there, then tap below if still waiting.", "电脑扫码或粘贴回执，点「开始直连」。若仍在等待，立即点下方按钮。")}</p>
     ${qr ? `<img class="reply-qr" alt="${t("Connection response", "连接回执")}" src="${h(qr)}">` : ""}
     <div class="busy-link"><i class="pulse-dot"></i><span id="remaining"></span></div>
     ${action(t("Hub started · Connect", "电脑已开始，立即连接"), "start-checks", "primary", icon("link"))}
     ${summary(session)}
     ${session.missingMapping && !session.report ? hint(t("Phone: no mapped STUN address", "手机未获取到 STUN 映射地址"), "warn") : ""}
     ${session.hostMissing && !session.report ? hint(t("Hub: no mapped STUN address", "电脑未获取到 STUN 映射地址"), "warn") : ""}
     ${action(t("Copy response", "复制回执"), "copy-answer", "", icon("copy"))}
     <details><summary>${t("Show response text", "显示回执文本")}</summary><textarea aria-label="${t("Response", "回执")}" rows="4" readonly id="answer-text"></textarea></details>
     <div class="small-note">${t("Use a private channel. This response expires with the invitation.", "请通过可信渠道传递，回执随本次邀请一起过期。")}</div>`,
    );
    $("#answer-text").value = pending;
    $("#start-checks").onclick = async () => {
      if (switching || link !== session || session.up) return;
      pending = "";
      if (offer.relay) {
        page(
          "connecting",
          `${banner}<h1>${t("Connecting securely", "正在建立加密连接")}</h1>
          <b id="connection-stage" role="status">${t("Contacting Cloudflare", "正在连接 Cloudflare")}</b>
          <p>${t("Keep both screens open. You’ll see an 8-digit code after both devices verify each other.", "请保持两端页面打开。手机和电脑互相验证后，会显示 8 位配对码。")}</p>
          <div class="instructions"><b>${t("End-to-end encrypted", "端到端加密")} · TLS 1.3</b><small>${h(new URL(offer.relay.url).hostname)}</small></div>`,
        );
        await session.startChecks();
        return;
      }
      page(
        "connecting",
        `${banner}<h1>${t("Checking the direct path", "正在尝试直连")}</h1>
        ${session.report ? `<b id="connection-stage" role="status">${t("Waiting for a verified hub check", "等待电脑发来的有效连接检查")}</b>` : ""}
        <p role="status">${t("Keep both screens open. Connection checks retry automatically. No relay is used.", "请保持两端页面打开。连接检查会自动重试，不使用中转。")}</p>
        ${
          summary(session) ||
          `<div class="instructions"><b>${t("Address discovery", "地址发现")}</b>
        <p>${!offer.stun ? t("STUN not configured", "未配置 STUN") : t("Hub", "电脑") + " · " + (session.hostMissing ? t("No mapping", "无映射") : t("Mapped", "已获取映射")) + " / " + t("Phone", "手机") + " · " + (session.missingMapping ? t("No mapping", "无映射") : t("Mapped", "已获取映射"))}</p></div>`
        }`,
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
      session.end(
        Object.hasOwn(errors, e.message)
          ? e.message
          : useNative
            ? "engine"
            : "offline",
      );
  }
}
window.addEventListener("pagehide", () => link?.end());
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
function remembered() {
  return Boolean(available() && window.Handset?.remembered?.());
}
function savedActions() {
  return `<div class="instructions"><h2>${t("Trusted computer", "已信任的电脑")}</h2>
    ${action(t("Reconnect", "重新连接"), "resume-hub", "primary", icon("lock"))}
    ${action(t("Forget on this phone", "从本机移除"), "forget-hub", "ghost")}
  </div>`;
}
function bindSaved() {
  if ($("#resume-hub")) $("#resume-hub").onclick = resumeHub;
  if ($("#forget-hub"))
    $("#forget-hub").onclick = () => {
      link?.end();
      link = null;
      page(
        "forget",
        `<h1>${t("Forget this computer?", "忘记这台电脑？")}</h1>
    <p>${t("This erases your sign-in key. Remove trust on the computer before pairing again. Submitted tasks continue.", "本机将删除登录密钥，已提交的任务继续运行。重新配对前，请在电脑「手机控制」中撤销旧授权。")}</p>
    ${action(t("Forget on this phone", "确认从本机移除"), "confirm-forget", "primary")}`,
      );
      $("#confirm-forget").onclick = () =>
        home(window.Handset.forget() ? "left" : "unreadable");
    };
}
function resumeHub() {
  if (!remembered()) return home();
  link?.end();
  page(
    "resume",
    `${banner}
    <div class="copy-intro"><div class="direct-tag">${icon("lock", 14)} ${t("Trusted device", "已信任设备")}</div>
    <h1>${t("Opening your dashboard", "正在进入总控台")}</h1></div>
    <div class="busy-link"><span class="spinner"></span><b id="connection-stage" role="status">${t("Checking device identity…", "正在验证设备身份…")}</b></div>
    <p id="resume-tip">${t("Keep the computer running. We'll reconnect automatically when the network returns.", "请保持电脑总控运行。切换网络或短暂离线后，手机会自动恢复连接。")}</p>
    ${action(t("Retry now", "立即重试"), "resume-hub")}
    ${action(t("Forget this computer", "忘记这台电脑"), "forget-hub", "ghost")}`,
  );
  bindSaved();
  const session = new NativeLink((why) => {
    if (session !== link) return;
    if (why === "revoked" || why === "left") window.Handset.forget();
    if (switching) {
      sessionStorage.setItem("direct-reason", why);
      location.replace("/");
    } else home(why);
  });
  link = session;
  const started = Date.now();
  timer = setInterval(() => {
    if (Date.now() - started < 25000 || !$("#resume-tip")) return;
    $("#resume-tip").textContent = t(
      "Still trying. Check the computer and network. If access was removed or the project changed, forget this computer and pair again.",
      "仍在重试。请确认电脑在线且总控已打开。若已撤销信任或更换项目，请忘记这台电脑并重新配对。",
    );
  }, 1500);
  session.resume(async () => {
    if (link !== session) return;
    clearInterval(timer);
    switching = true;
    window.loomfleetDirect = session;
    await import("./phone.js");
  });
}
if (remembered() && (!reason || reason === "offline")) resumeHub();
else home(reason || "");
