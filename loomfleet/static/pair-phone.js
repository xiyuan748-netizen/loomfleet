// The phone never loads this module or receives a desktop session.
import {
  $,
  all,
  activeNodes,
  api,
  bindForm,
  boxIcon,
  button,
  confirmDialog,
  ctx,
  dialog,
  field,
  h,
  hint,
  icon,
  maybe,
  nodeName,
  notify,
  on,
  option,
  stem,
  submit,
  t,
  timestamp,
} from "./common.js";
import {
  directIntro,
  directLost,
  connectionNote,
  checkProgress,
  confirmDirect,
  linkWizard,
  awaitingLink,
  checkAnswer,
  connectActions,
  stopScanner,
  approvalHeader,
  routeSummary,
} from "./direct-phone.js";

const title = t("Phone control", "手机控制");
const accessNote = t(
  "Your phone only needs a browser. Keep the hub and workers running. Closing the phone page won't interrupt accepted tasks.",
  "手机用浏览器就能派单。请保持总控和执行设备运行，关闭手机页面不影响已提交的任务。",
);
const revokeNote = t(
  "This ends access to the hub. Already submitted tasks keep running. Cancel them in Task history if needed.",
  "断开后手机无法继续访问。已经提交的任务会继续执行，如需停止请到任务记录取消。",
);
let state = null;
let countdown, watcher;
let ownedWindow = "";
let sequence = 0;

function clock(remaining) {
  return (
    Math.floor(remaining / 60) + ":" + String(remaining % 60).padStart(2, "0")
  );
}
function routeOptions(s) {
  const remote = s.remote;
  const body = s.route_error
    ? hint(
        t(
          "Fix LOOM_MOBILE_ALLOW on the hub. Enter specific source networks.",
          "请在总控的 LOOM_MOBILE_ALLOW 中填入指定的手机来源网段。",
        ),
        "warn",
      )
    : !remote
      ? `<p>${t("For cellular access you need an approved route to the hub. A domain gives your phone an address to look up. You still need a reachable endpoint or an authorized private network.", "使用手机流量时，需要一条已获准、能到达总控的网络路径。域名能提供网址，还需可达的公网入口或已获准的专网。")}</p>`
      : !remote.addresses.length
        ? hint(
            t(
              "No local interface matches the configured source networks.",
              "没有与已配置来源网段匹配的本地网卡。",
            ),
            "warn",
          )
        : `<div class="form">
    <p>${remote.public ? t("Public HTTPS · only use a phone-trusted certificate and dedicated host name.", "公网 HTTPS · 仅使用手机已信任的证书和专用主机名。") : t("Routed private network · both devices must have a route.", "跨内网 · 确保手机与总控之间存在路由。")}</p>
    ${field(t("Listen on", "监听地址"), "remote-ip", `<select id="remote-ip">${remote.addresses.map((a) => option(a, a)).join("")}</select>`)}
    <small>${t("Allowed sources", "允许的手机来源")} · ${h(remote.networks.join(", "))}</small>
    ${button(t("Pair across networks", "开启跨网配对"), "phone-remote", "wifi")}
    </div>`;
  return `<details id="phone-route"><summary>${t("Other networks & public HTTPS", "跨网络与公网 HTTPS")}</summary>${body}
  <div class="route-check">
    ${button(t("Check settings offline", "离线检查配置"), "phone-check", "verified")}
    <small>${t("Reads this hub’s settings without opening a port or contacting the internet.", "仅检查总控本机配置，不开放端口，不访问外网。")}</small>
    <div id="route-status" role="status" aria-live="polite"></div>
  </div></details>`;
}

function diagnostic(report) {
  const instructions = [];
  if (report.sources !== "set")
    instructions.push(
      t(
        "Set LOOM_MOBILE_ALLOW to the phone’s approved source IP or a narrow network range. Do not use a default route.",
        "用 LOOM_MOBILE_ALLOW 指定手机获准的来源 IP 或小范围网段，不能允许所有来源。",
      ),
    );
  if (report.interface === "unavailable" || report.interface === "choose")
    instructions.push(
      t(
        "Choose a local hub address matching the phone’s IP family. Set LOOM_MOBILE_BIND if it differs from the worker interface.",
        "选择与手机来源同为 IPv4 或 IPv6 的总控地址。若和执行端使用不同网卡，请设置 LOOM_MOBILE_BIND。",
      ),
    );
  if (report.interface === "local_only")
    instructions.push(
      t("This hub allows local connections only.", "此总控仅接受本机连接。"),
    );
  if (report.ports !== "valid")
    instructions.push(
      t(
        "Check LOOM_MOBILE_PORT and LOOM_MOBILE_PUBLIC_PORT. Use a separate local phone port from 1024 to 65535.",
        "检查 LOOM_MOBILE_PORT 与 LOOM_MOBILE_PUBLIC_PORT。手机本地端口需独立，范围 1024 到 65535。",
      ),
    );
  if (
    report.tls === "missing" ||
    (report.scope === "unknown" && report.sources !== "set")
  )
    instructions.push(
      t(
        "For public HTTPS, set LOOM_MOBILE_NAME, LOOM_MOBILE_CERT and LOOM_MOBILE_KEY on the hub. Use a certificate trusted by the phone.",
        "公网 HTTPS 需要在总控设置 LOOM_MOBILE_NAME、LOOM_MOBILE_CERT 和 LOOM_MOBILE_KEY，使用手机信任的证书。",
      ),
    );
  if (report.tls === "untrusted" || report.tls === "invalid")
    instructions.push(
      t(
        "Check the HTTPS name, certificate dates, chain of trust and matching key. Keep the private key on the hub.",
        "检查 HTTPS 名称、证书有效期、信任链和配套密钥。私钥应留在总控。",
      ),
    );
  if (report.tls === "local_leaf")
    instructions.push(
      t(
        "This private route will use a local certificate. Verify its full fingerprint on the phone or use a trusted certificate.",
        "这条专网路径会使用本机生成的证书。请在手机核对完整指纹或换用可信证书。",
      ),
    );
  if (report.workers === "unrestricted")
    instructions.push(
      t(
        "To keep workers on the LAN, set LOOM_BIND to the hub’s LAN address and restrict worker traffic in the firewall.",
        "若执行端只走局域网，将 LOOM_BIND 设为总控的局域网 IP，并用防火墙限制执行端流量。",
      ),
    );
  const heading = report.configured
    ? t("Local settings checked", "本机配置检查通过")
    : t("Setup incomplete", "配置尚未就绪");
  const note = t(
    "The route, port availability and phone’s trust still need a real connection test. See docs/phone.md.",
    "还需实际验证网络可达、端口可用和手机信任。详见 docs/phone.zh-CN.md。",
  );
  return `<h3>${heading}</h3>${instructions.length ? `<ul>${instructions.map((line) => `<li>${h(line)}</li>`).join("")}</ul>` : ""}<small>${note}</small>`;
}
function intro(s) {
  const addresses = s.addresses;
  const loopback =
    addresses.length &&
    addresses.every((ip) => ["127.0.0.1", "::1"].includes(ip));
  return `${s.last_direct_check ? hint(t("Last check · ", "上次连接 · ") + checkProgress(s.last_direct_check, true), "warn") : ""}${directIntro(s.direct_options)}<div class="phone-intro">${boxIcon("phone", "indigo")}<div><h3>${t("Connect on the same Wi-Fi", "连上同一个 Wi-Fi")}</h3><p>${accessNote}</p></div></div>
  ${addresses.length ? field(t("Hub address on your network", "局域网内的总控地址"), "phone-ip", `<select id="phone-ip">${addresses.map((a) => option(a, a)).join("")}</select>`) : hint(t("No private address found. Connect to your trusted Wi-Fi and reopen this panel.", "未找到内网地址。请连接可信的局域网，再打开这里。"), "warn")}
  ${maybe(loopback, hint(t("This test hub accepts connections from this computer only.", "这个测试总控只接受本机连接。"), "warn"))}
  <div class="phone-steps">
  <div>${icon("wifi")}<span>${t("Open an HTTPS pairing page for three minutes on this network only. Use a trusted network.", "仅在所选内网开启 3 分钟 HTTPS 配对。请使用可信网络。")}</span></div>
  <div>${icon("phone")}<span>${t("Scan with your phone, then enter its code here to choose files and permissions.", "手机扫码，把手机显示的配对码填回电脑，选择文件与权限。")}</span></div>
  <div>${icon("lock")}<span>${t("Access ends on expiry, project change, hub restart or manual disconnection.", "到期、切换项目、重启总控或手动断开都会结束授权。")}</span></div></div>${routeOptions(s)}`;
}
function trustedStage(s) {
  if (
    s.sessions?.some((p) => p.trusted) &&
    ["interrupted", "relay_wait"].includes(s.stage)
  )
    return t(
      "Waiting for the trusted phone · reconnects automatically",
      "等待受信任手机上线 · 将自动重连",
    );
  return checkProgress(s.stage);
}
function sessions(s) {
  const trusted = s.sessions.some((p) => p.trusted);
  return `<div class="phone-intro">${boxIcon("phone", "green")}<div><h3>${t("Connected phones", "已授权的手机")} · ${s.sessions.length}</h3>${s.direct ? routeSummary(s) + `<p id="direct-live" role="status">${h(trustedStage(s))}</p><p>${trusted ? t("Closing the app or changing networks keeps the same access. Revoke it here if you lose the phone.", "关闭应用、切换网络或重启总控后，手机会按原权限自动登录。手机丢失时，请在这里撤销信任。") : t("Temporary access. Keep the app open. Pair again after the session ends.", "本次为临时授权。请保持应用打开，会话结束后需重新配对。")}</p>` : `<p>${accessNote}</p>`}</div></div>
  <div class="phone-sessions">${s.sessions
    .map(
      (p) => `<article>
  <div class="between"><div><b>${h(p.name)}</b><p>${h(p.peer)} · ${p.trusted ? t("Trusted until revoked or the project changes", "已信任 · 撤销或切换项目后失效") : p.expires === null ? t("Until disconnect or hub restart", "断开或重启总控时失效") : t("Until ", "有效至 ") + h(timestamp(p.expires))}</p></div>
  ${button(p.trusted ? t("Revoke trust", "撤销信任") : t("Disconnect", "断开"), "phone-revoke", "x", "small text-danger", p.ref)}</div>
  <details><summary>${p.workers.length} ${t("workers", "台设备")} · ${p.files.length} ${t("files", "个文件")} · ${p.models ? t("Agents allowed", "允许调用 Agent") : t("Local tools only", "仅本地工具")}</summary>
  ${p.autonomous ? `<p>${t("Automatic delivery allowed when enabled in this workspace.", "已授权自主交付，随工作区开关生效。")}</p>` : ""}
  <p>${p.manage ? t("May view results and control tasks in this project.", "可查看和控制当前项目的任务。") : t("Only tasks sent by this phone session.", "仅可控制此次连接创建的任务。")}</p>
  <p>${p.workers.map((id) => h(nodeName(id))).join(" · ")}</p>
  ${maybe(p.files.length, `<pre class="raw">${h(p.files.join("\n"))}</pre>`)}<small>${t("Connection", "连接编号")} · ${h(p.ref)}</small></details>
  </article>`,
    )
    .join("")}</div>`;
}
const agents = (n) =>
  (n.engines || []).filter((e) => e !== "builtin" && e !== "auto");
function workerChoice([id, n]) {
  return `<label class="check"><input type="checkbox" name="pworker" value="${h(id)}" checked><span>${h(nodeName(id))}<small>${h(agents(n).join(", ") || t("Local tools", "本地工具"))} · ${n.online ? t("Online", "在线") : t("Offline", "离线")}</small></span></label>`;
}
function pairing(s) {
  const maximum = ctx.board.limits.phone_hours;
  const nodes = activeNodes();
  const modelOptions = nodes.some(([, n]) => agents(n).length);
  const lead = s.direct
    ? approvalHeader(s, clock(s.remaining))
    : `<div class="phone-pair">
  <div class="phone-qr"><img width="156" height="156" src="${h(s.qr)}" alt="${t("Address QR code", "手机访问地址二维码")}"></div>
  <div class="phone-scan">
  <div class="between"><h3>${t("Scan with your phone", "用手机相机扫码")}</h3><span id="phone-clock" class="tag">${clock(s.remaining)}</span></div>
  <p>${s.remote ? t("Use your phone's browser from an allowed network.", "请从允许的来源网络用手机浏览器访问。") : t("Or open this address in your phone browser on the same Wi-Fi.", "也可以在同一 Wi-Fi 下用手机浏览器打开此地址。")}</p>
  <code>${h(s.url)}</code>
  ${field(t("8-digit code shown on your phone", "手机显示的 8 位配对码"), "phone-code", `<input id="phone-code" form="approve-phone" type="text" autocomplete="off" inputmode="numeric" pattern="[0-9]{8}" required maxlength="8" placeholder="00000000">`)}
  </div></div>
  <details class="phone-trust"><summary>${s.custom ? t("Configured HTTPS certificate", "已配置 HTTPS 证书") : t("Local certificate · check before connecting", "本地证书 · 连接前请核对")}</summary>
  <p>${t("If your phone warns about a certificate, verify its full SHA-256 fingerprint against this computer. If unavailable or different, stop and use a trusted LAN certificate. Never install a root from the pairing page.", "若手机提示证书警告，请核对证书的完整 SHA-256 指纹。无法查看或不一致时请停止，改用手机已信任的局域网证书。配对页不会要求安装根证书。")}</p>
  <code>SHA-256<br>${h(s.fingerprint)}</code></details>`;
  return `${lead}<form id="approve-phone" class="form">
  <div class="phone-perms">
  <div class="between"><h3>${t("Access", "授权范围")}</h3><select id="phone-hours" aria-label="${t("Access duration", "授权时长")}">${[
    1, 8, 24, 168,
  ]
    .filter((n) => !maximum || n <= maximum)
    .map((n) =>
      option(
        n,
        n + t(n === 1 ? " hour" : " hours", " 小时"),
        !s.can_trust && n === 8,
      ),
    )
    .join(
      "",
    )}${s.can_trust ? option("trusted", t("Trust this phone", "信任此手机"), true) : ""}${option("custom", t("Custom", "自定义"))}${maximum ? "" : option("session", t("Until disconnect", "直至断开"))}</select></div>
  ${s.can_trust ? `<div id="trust-help">${hint(t("Automatically reconnects after switching networks or restarting either device. This grant lasts until revoked or the project changes. A timed selection is temporary.", "切网或重开应用后自动连接。此项长期有效，直到撤销信任或切换项目。若只想临时使用，请改选授权时长。"))}</div>` : ""}
  <div id="custom-phone" hidden>${field(t("Hours", "小时数"), "phone-custom", `<input type="number" min="1" max="${maximum || 50000000}" value="1" required disabled id="phone-custom">`)}</div>
  <details><summary>${t("Workers", "可派单设备")} · <span id="phone-worker-count">${nodes.length}</span> / ${nodes.length}</summary><div class="choices">${nodes.map(workerChoice).join("")}</div></details>
  <details id="phone-pick"><summary>${t("Share files", "授权文件")} · <span id="phone-file-count">0</span> / ${ctx.board.limits.files || "∞"}</summary>
  <p>${t("These paths can be read again for new tasks, including later changes.", "后续任务可重新读取所选路径，包含之后的内容变化。")} ${h(stem(ctx.board.project))}</p>
  <div id="phone-picker"></div></details>
  <label class="check"><input type="checkbox" id="phone-models" ${modelOptions ? "" : "disabled"}><span>${t("Allow Agent tasks", "允许调用电脑上的 Agent")}<small>${modelOptions ? t("Providers may receive selected text and charge your account. File changes require your approval by default.", "服务商可能接收所选文本并计费。文件修改默认在电脑确认。") : t("Enable an Agent on a worker first. The phone can already run local tools.", "如需启用，请先在执行设备上配置 Agent。手机仍可使用本地工具。")}</small></span></label>
  ${ctx.board.autonomous && modelOptions ? `<label class="check"><input type="checkbox" id="phone-delivery" disabled><span>${t("Allow automatic delivery for this phone", "允许此手机自主交付")}<small>${t("Agent tasks can create files and update selected text after review. Skip per-task cost prompts. Requires Agent access.", "授权 Agent 后可选。复核通过后可新增文件或更新已选文本，不再逐单确认费用和写入。")}</small></span></label>` : ""}
  <label class="check"><input type="checkbox" id="phone-manage"><span>${t("Control other tasks in this project", "管理当前项目的其他任务")}<small>${t("Includes names, results, pausing and cancellation. Off by default. No access to hub settings.", "可看任务名称和结果、暂停或取消任务。默认只管理本次手机派单，不能改总控设置。")}</small></span></label>
  </div></form>`;
}

function selected(name) {
  return all(`input[name="${name}"]:checked`).map((n) => n.value);
}
async function files() {
  const area = $("#phone-picker");
  if (!area || area.hasChildNodes() || !$("#phone-pick").open) return;
  area.textContent = t("Loading…", "正在读取…");
  try {
    const paths = await api("asset_catalog");
    if (!area.isConnected) return;
    if (!paths.length) {
      area.textContent = t(
        "No matching files in this project.",
        "该项目下暂无可选文件。",
      );
      return;
    }
    area.innerHTML = `<input type="search" autocomplete="off" placeholder="${t("Search files", "搜索文件")}" aria-label="${t("Search files", "搜索文件")}">
      <div class="file-list">${paths.map((p) => `<label class="check"><input type="checkbox" name="pfile" value="${h(p)}"><span>${h(p)}</span></label>`).join("")}</div>
      ${maybe(ctx.board.limits.catalog && paths.length === ctx.board.limits.catalog, `<small>${t("Catalog limit reached", "已达到列表上限")}</small>`)}`;
    area.querySelector('input[type="search"]').oninput = (e) => {
      const q = e.target.value.toLowerCase();
      for (const box of area.querySelectorAll('[name="pfile"]'))
        box.closest("label").hidden = !box.value.toLowerCase().includes(q);
    };
    area.onchange = (e) => {
      if (
        ctx.board.limits.files &&
        selected("pfile").length > ctx.board.limits.files
      ) {
        e.target.checked = false;
        notify(
          t("File count exceeds hub settings.", "文件数量超过总控设定的上限。"),
          true,
        );
      }
      $("#phone-file-count").textContent = selected("pfile").length;
    };
  } catch (error) {
    area.textContent = error.message;
  }
}
async function approve() {
  const el = $("#approve-phone");
  const duration = $("#phone-hours").value;
  const payload = {
    window: state.window,
    code: $("#phone-code").value,
    workers: selected("pworker"),
    files: selected("pfile"),
    models: $("#phone-models").checked,
    allow_delivery: $("#phone-delivery")?.checked === true,
    manage: $("#phone-manage").checked,
    trusted: duration === "trusted",
    hours:
      duration === "session" || duration === "trusted"
        ? 0
        : Number(duration === "custom" ? $("#phone-custom").value : duration),
    until_disconnect: duration === "session",
  };
  if (!payload.workers.length)
    throw new Error(t("Choose at least one worker.", "请至少选择一台设备。"));
  if (
    payload.models &&
    !payload.workers.some((id) => agents(ctx.board.nodes[id] || {}).length)
  )
    throw new Error(
      t(
        "Select a worker with an enabled Agent.",
        "请选择已启用 Agent 的设备。",
      ),
    );
  if (
    payload.trusted ||
    payload.until_disconnect ||
    payload.models ||
    payload.manage ||
    payload.files.length
  ) {
    const msg = [
      payload.workers.length + t(" workers", " 台设备"),
      payload.files.length + t(" shared files", " 个授权文件"),
      payload.trusted
        ? t(
            "Trust this phone until revoked or the project changes, including after restarts",
            "信任此手机，重启后仍可登录，直到撤销或切换项目",
          )
        : payload.until_disconnect
          ? t(
              "Until disconnect, revocation, project change or hub restart",
              "直至断开、撤销、切换项目或重启总控",
            )
          : payload.hours + t(" h", " 小时"),
      payload.allow_delivery
        ? t(
            "Agents can spend model budget and apply reviewed changes without further prompts",
            "允许 Agent 使用模型额度并自动合并复核通过的修改，后续不再逐项确认",
          )
        : payload.models
          ? t(
              "Agent tasks may incur costs. Approve file changes on the computer.",
              "允许调用 Agent，可能产生费用。文件写入由电脑确认",
            )
          : "",
      payload.manage
        ? t(
            "Can view and stop existing tasks in this project",
            "可查看和停止当前项目的已有任务",
          )
        : "",
    ]
      .filter(Boolean)
      .join(" · ");
    if (
      !(await confirmDialog(
        t("Approve phone access?", "确认授权这部手机？"),
        msg,
        t("Approve", "确认授权"),
      )) ||
      !el.isConnected
    )
      return;
  }
  await command("mobile_approve", payload);
}
function resetPairing() {
  clearInterval(countdown);
  clearTimeout(watcher);
  stopScanner();
  if (state?.direct) state.invitation = state.qr = "";
  on("direct-copy", () => {});
}
function watchDirect(s, sheet) {
  // Never overwrite an in-progress paste, code or file selection on refresh.
  const active = () =>
    state === s && sheet.open && sheet.classList.contains("phone-admin");
  const tick = async () => {
    if (!active()) return;
    const seq = sequence;
    try {
      const live = await api("mobile_status");
      if (!active()) return;
      const progress = $("#direct-progress");
      if (live.stage) s.stage = live.stage;
      const badge = $("#direct-live");
      if (badge && live.stage && live.direct)
        badge.textContent = trustedStage(live);
      if (progress && live.phase === "connecting")
        progress.textContent =
          checkProgress(live.stage) +
          " · " +
          live.elapsed +
          t(" s · retries enabled", " 秒 · 已启用自动重试");
      if (
        seq === sequence &&
        (s.window !== live.window ||
          !!awaitingLink(s) !== !!awaitingLink(live) ||
          !live.direct ||
          s.sessions.length !== live.sessions.length)
      ) {
        if (s.window && s.window !== live.window) ownedWindow = "";
        display(live);
        if (!live.enabled)
          notify(
            s.phase === "connecting"
              ? connectionNote(s) +
                  " · " +
                  checkProgress(live.last_direct_check || s.stage, true)
              : s.via === "cloudflare"
                ? t("Encrypted relay session ended.", "加密中转会话已结束。")
                : directLost,
            true,
          );
        ctx.refresh().catch(() => {});
        return;
      }
    } catch {
      // Let the normal dashboard show connection errors.
    }
    if (active()) watcher = setTimeout(tick, s.window ? 1000 : 3000);
  };
  watcher = setTimeout(tick, 800);
}
function display(s) {
  resetPairing();
  state = s;
  let body, foot;
  if (!s.enabled && s.trust_unavailable) {
    body = hint(
      t(
        "A trusted phone is saved but its secure link could not start. Check the relay and local key file or revoke trust.",
        "已保存受信任手机，暂时无法启动加密连接。请检查中转和本机密钥文件，也可撤销后重新配对。",
      ),
      "warn",
    );
    foot =
      button(t("Revoke trust", "撤销信任"), "phone-stop", "x", "text-danger") +
      button(t("Close", "关闭"), "close");
  } else if (!s.enabled) {
    body = intro(s);
    foot =
      button(t("Close", "关闭"), "close") +
      (s.addresses.length
        ? button(
            t("Pair on LAN · 3 min", "局域网配对 · 3 分钟"),
            "phone-open",
            "phone",
            "primary",
          )
        : "");
  } else if (awaitingLink(s)) {
    body = linkWizard(s, clock(s.remaining));
    foot =
      button(t("Cancel pairing", "取消配对"), "phone-cancel") +
      (s.phase === "offer"
        ? submit(
            s.via === "cloudflare"
              ? t("Connect securely", "开始加密连接")
              : t("Connect", "开始直连"),
            "return-direct",
            "link",
          )
        : "");
  } else if (s.window) {
    body = pairing(s);
    foot =
      button(t("Cancel pairing", "取消配对"), "phone-cancel") +
      submit(t("Connect phone", "连接手机"), "approve-phone");
  } else {
    body = sessions(s);
    foot =
      button(t("Turn off", "关闭手机控制"), "phone-stop", "x", "text-danger") +
      (s.direct
        ? button(t("Done", "完成"), "close", "check", "primary")
        : button(
            t("Pair another phone", "连接另一部手机"),
            "phone-open",
            "plus",
            "primary",
          ));
  }
  const sheet = dialog(title, body, foot, "sheet", "phone-admin");
  if (s.direct) watchDirect(s, sheet);
  if ($("#return-direct")) {
    connectActions(s);
    bindForm("#return-direct", () =>
      command("mobile_answer", { window: s.window, code: checkAnswer() }),
    );
    const input = $("#direct-answer");
    const send = $('button[form="return-direct"]');
    input.oninput = () => {
      send.disabled = !/^LFA1\.[A-Za-z0-9_-]+$/.test(input.value.trim());
    };
    input.oninput();
  }
  if ($("#remote-ip"))
    $("#remote-ip").onchange = () => {
      $("#route-status").textContent = "";
    };
  if (s.enabled && s.remote) {
    const network = s.public
      ? t("Public HTTPS", "公网 HTTPS")
      : t("Routed private network", "跨内网");
    sheet
      .querySelector(".dialog-body")
      .insertAdjacentHTML(
        "afterbegin",
        hint(network + " · " + s.networks.join(", "), "warn"),
      );
  }
  if ($("#approve-phone")) {
    $("#phone-hours").onchange = () => {
      if ($("#trust-help"))
        $("#trust-help").hidden = $("#phone-hours").value !== "trusted";
      $("#custom-phone").hidden = $("#phone-custom").disabled =
        $("#phone-hours").value !== "custom";
    };
    $("#phone-pick").ontoggle = files;
    const delivery = $("#phone-delivery");
    if (delivery) {
      $("#phone-models").addEventListener("change", (e) => {
        delivery.disabled = !e.target.checked;
        if (delivery.disabled) delivery.checked = false;
      });
    }
    $("#approve-phone").onchange = () =>
      ($("#phone-worker-count").textContent = selected("pworker").length);
    $("#phone-code").oninput = (e) =>
      (e.target.value = e.target.value.replace(/\D/g, "").slice(0, 8));
    bindForm("#approve-phone", approve);
    if (s.direct) $("#phone-code").focus();
  }
  if (s.window) {
    const deadline = Date.now() + s.remaining * 1000;
    countdown = setInterval(() => {
      if (!sheet.open || !$("#phone-clock")) {
        clearInterval(countdown);
        return;
      }
      const remaining = Math.ceil((deadline - Date.now()) / 1000);
      $("#phone-clock").textContent = clock(Math.max(0, remaining));
      if (remaining <= 0) {
        clearInterval(countdown);
        $("#phone-clock").textContent = t("Expired", "已过期");
        command("mobile_status", {}, true).catch(() => {});
      }
    }, 500);
  }
}
async function command(op, data = {}, fromSheet = false) {
  const seq = ++sequence;
  let result;
  try {
    result = await api(op, data);
  } catch (e) {
    const messages = {
      "Use the complete response from the Android app.": t(
        "Paste the full response or scan it again.",
        "请粘贴完整回执，或重新扫码。",
      ),
      "That response belongs to a different invitation.": t(
        "Use the response for the current invitation.",
        "该回执与当前邀请不匹配，请核对邀请编号。",
      ),
      "Direct setup unavailable.": t(
        "No direct network address available.",
        "找不到可用于直连的网络地址。",
      ),
      "Direct connection ended.": directLost,
      "Encrypted relay unavailable.": t(
        "Encrypted relay unavailable. Check the local settings.",
        "加密中转不可用，请检查本机配置。",
      ),
      "Pairing code did not match. Check your phone.": t(
        "Check the code displayed on your phone.",
        "配对码不匹配，请核对手机上的数字。",
      ),
      "Pairing expired. Start again.": t(
        "Pairing expired. Start again.",
        "配对已过期，请重新开始。",
      ),
    };
    throw new Error(messages[e.message] || e.message);
  }
  if (
    seq !== sequence ||
    ((op !== "mobile_status" || fromSheet) &&
      (!$("#sheet").open || !$("#sheet").classList.contains("phone-admin")))
  ) {
    if (["mobile_begin", "mobile_direct"].includes(op) && result.window)
      api("mobile_cancel", { window: result.window }).catch(() => {});
    return;
  }
  if (["mobile_begin", "mobile_direct"].includes(op))
    ownedWindow = result.window;
  if (!result.window) ownedWindow = "";
  display(result);
  if (op !== "mobile_status") await ctx.refresh();
}
on("phone", () => command("mobile_status"));
on("phone-relay", async (_, btn) => {
  const host = state.direct_options?.relay_host;
  if (
    !host ||
    !(await confirmDialog(
      t("Create a 3-minute relay invitation?", "创建 3 分钟加密中转邀请？"),
      t(
        "Use only an approved network. Cloudflare sees the endpoints, duration and traffic size. Device certificates protect task content. Keep the invitation private. ",
        "请仅在获准的网络使用。Cloudflare 可看到两端地址、连接时长和流量大小。设备间加密保护任务内容。请勿分享邀请。",
      ) + host,
      t("Create invitation", "生成邀请"),
    )) ||
    !btn.isConnected ||
    !$("#sheet").open
  )
    return;
  btn.disabled = true;
  try {
    await command("mobile_direct", { via: "cloudflare" });
  } finally {
    if (btn.isConnected) btn.disabled = false;
  }
});
on("phone-direct", async (_, btn) => {
  if (
    (await confirmDirect(state.direct_options)) &&
    btn.isConnected &&
    $("#sheet").open
  ) {
    btn.textContent = t("Preparing…", "正在准备…");
    try {
      await command("mobile_direct");
    } finally {
      if (btn.isConnected) btn.textContent = t("Android direct", "安卓直连");
    }
  }
});
on("phone-check", async () => {
  const target = $("#route-status");
  const address = $("#remote-ip")?.value;
  const result = await api("mobile_check", { address });
  if (target?.isConnected && $("#remote-ip")?.value === address) {
    target.innerHTML = diagnostic(result);
    target.scrollIntoView({ block: "nearest" });
  }
});
on("phone-open", () =>
  command("mobile_begin", {
    address: $("#phone-ip")?.value || state.address,
    remote: state.enabled && state.remote === true,
  }),
);
on("phone-remote", async () => {
  const cfg = state.remote,
    address = $("#remote-ip").value;
  const confirmation = [
    cfg.name || address,
    cfg.networks.join(", "),
    t(
      "Only continue if you control the route and trust these source networks. This will not change your router or firewall.",
      "请确认你掌控访问路径并信任这些来源。此操作不会修改路由器或防火墙。",
    ),
  ].join(" · ");
  if (
    await confirmDialog(
      cfg.public
        ? t("Open public phone HTTPS?", "启用公网手机 HTTPS？")
        : t("Open routed phone access?", "启用跨网访问？"),
      confirmation,
      t("Open pairing", "开始配对"),
    )
  )
    await command("mobile_begin", { address, remote: true });
});
on("phone-cancel", () => command("mobile_cancel", { window: state.window }));
on("phone-revoke", async (ref) => {
  const trusted = state.sessions?.some((p) => p.ref === ref && p.trusted);
  if (
    await confirmDialog(
      trusted
        ? t("Revoke trust for this phone?", "撤销这部手机的信任？")
        : t("Disconnect this phone?", "断开这部手机？"),
      trusted
        ? t(
            "Automatic sign-in ends. Future connections require pairing. Submitted tasks will continue.",
            "自动登录将失效，再次连接需要重新配对。已提交的任务继续执行。",
          )
        : revokeNote,
      trusted ? t("Revoke trust", "撤销信任") : t("Disconnect", "确认断开"),
      true,
    )
  )
    await command("mobile_revoke", { ref });
});
on("phone-stop", async () => {
  if (
    await confirmDialog(
      t("Turn off phone access?", "关闭手机控制？"),
      revokeNote,
      t("Turn off", "确认关闭"),
      true,
    )
  )
    await command("mobile_stop");
});
$("#sheet").addEventListener("close", () => {
  if ($("#sheet").open || !$("#sheet").classList.contains("phone-admin"))
    return;
  sequence++;
  resetPairing();
  if (state?.direct) $("#sheet").replaceChildren();
  if (ownedWindow)
    api("mobile_cancel", { window: ownedWindow })
      .then(() => ctx.refresh())
      .catch(() => {});
  state = null;
  ownedWindow = "";
});
