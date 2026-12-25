import {
  $,
  all,
  boxIcon,
  button,
  field,
  h,
  hint,
  icon,
  iconBtn,
  option,
  queueMessage,
  t,
} from "./ui.js";
export * from "./ui.js";
export const reason = (job) => queueMessage(job, ctx.board?.cap);
const token = location.hash.substring(1);
if (location.hash)
  history.replaceState(null, "", location.pathname + location.search);
if (/^[A-Za-z0-9_-]{32,100}$/.test(token)) {
  sessionStorage.removeItem("hub-access");
  try {
    const res = await fetch("/session", {
      method: "POST",
      headers: { Authorization: "Bearer " + token },
      credentials: "omit",
      redirect: "error",
      cache: "no-store",
      signal: AbortSignal.timeout(10000),
    });
    if (res.ok) sessionStorage.setItem("hub-access", (await res.json()).access);
  } catch {
    // Without a new session the launcher will show the locked view.
  }
}
export const ctx = {
  board: null,
  page: "home",
  filter: "",
  search: "",
  offset: 0,
  limit: 15,
  run: "",
  theme: localStorage.getItem("theme") || "auto",
  refresh: async () => {},
};
export const activeNodes = () =>
  Object.entries(ctx.board?.nodes || {}).filter(([, n]) => !n.revoked);
export function nodeName(id) {
  const n = ctx.board.nodes[id];
  if (!n?.name) return t("Unassigned", "未分配");
  const duplicate = activeNodes().some(
    ([key, other]) => key !== id && other.name === n.name,
  );
  return duplicate ? `${n.name} · ${n.invitation || id}` : n.name;
}
export function theme() {
  const dark =
    ctx.theme === "dark" ||
    (ctx.theme === "auto" &&
      matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  return dark;
}
theme();

export function hasSession() {
  return !!sessionStorage.getItem("hub-access");
}
export async function api(op, params = {}) {
  const response = await fetch("/control", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: "Bearer " + sessionStorage.getItem("hub-access"),
    },
    cache: "no-store",
    redirect: "error",
    credentials: "omit",
    body: JSON.stringify({ ...params, op }),
    signal: AbortSignal.timeout(100000),
  });
  if (response.status === 401) {
    sessionStorage.removeItem("hub-access");
    throw new Error(
      t("Open the console again from the hub.", "请从总控重新打开控制台。"),
    );
  }
  if (!response.ok) {
    const details = await response.json().catch(() => ({}));
    throw new Error(
      details.error || t("Could not complete this request.", "请求未完成。"),
    );
  }
  if (["export", "pair", "pair_batch"].includes(op)) return response.blob();
  return response.json();
}
export function download(name, blob) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.rel = "noopener";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
export const topDialog = () =>
  ["confirm", "overlay", "sheet"].map((id) => $("#" + id)).find((d) => d.open);
export function notify(message, bad = false) {
  const active = topDialog();
  const el = active?.querySelector(".notice") || $("#toast");
  clearTimeout(el.hideTimer);
  el.textContent = message;
  el.hidden = false;
  el.classList.toggle("error", bad);
  el.hideTimer = setTimeout(() => (el.hidden = true), bad ? 9500 : 4100);
}
export function dialog(title, body, foot = "", id = "sheet", kind = "") {
  const el = $("#" + id);
  el.className = kind;
  el.innerHTML = `<header class="dialog-head"><h2 id="${id}-title">${h(title)}</h2>${iconBtn(t("Close", "关闭"), "close", "x")}</header><div class="dialog-body">${body}</div><div class="notice" role="status" aria-live="polite" hidden></div>${foot ? `<footer class="dialog-actions">${foot}</footer>` : ""}`;
  if (!el.open) el.showModal();
  el.querySelector(".dialog-body").scrollTop = 0;
  return el;
}
export function confirmDialog(title, message, confirm, danger = false) {
  const review = Array.isArray(message);
  const body = review
    ? `<dl class="change-review">${message
        .map(
          ({ label, before, after, detail }) =>
            `<div><dt>${h(label)}</dt><dd><span>${t("Saved ", "原值 ")}${h(before)}</span>${icon("arrow", 16)}<b>${t("New ", "新值 ")}${h(after)}</b></dd>${detail ? `<dd class="subtext">${h(detail)}</dd>` : ""}</div>`,
        )
        .join("")}</dl>`
    : `<p>${h(message)}</p>`;
  const el = dialog(
    title,
    body,
    button(t("Cancel", "取消"), "close") +
      button(confirm, "accept", "", danger ? "danger" : "primary"),
    "confirm",
    review ? "change-dialog" : "narrow",
  );
  if (review) {
    const list = el.querySelector(".dialog-body");
    list.tabIndex = 0;
    list.setAttribute("role", "region");
    list.setAttribute("aria-label", t("Changes to review", "待确认的变更"));
  }
  el.returnValue = "";
  el.querySelector('[data-do="accept"]').onclick = () => el.close("yes");
  return new Promise((resolve) =>
    el.addEventListener("close", () => resolve(el.returnValue === "yes"), {
      once: true,
    }),
  );
}
export const actions = {};
export const on = (key, fn) => (actions[key] = fn);
export async function guard(task, control) {
  if (control?.disabled) return;
  if (control) {
    control.disabled = true;
    control.setAttribute("aria-busy", "true");
  }
  try {
    return await task();
  } catch (error) {
    notify(
      error.name === "TypeError"
        ? t(
            "Cannot reach the hub. Check that it is running.",
            "无法连接总控，请检查运行状态。",
          )
        : error.message,
      true,
    );
    if (error.name === "TypeError") console.error(error);
  } finally {
    if (control) {
      control.disabled = false;
      control.removeAttribute("aria-busy");
    }
  }
}
on("close", (_, btn) => btn.closest("dialog").close());
document.addEventListener("click", (event) => {
  const btn = event.target.closest("[data-do]");
  if (!btn || !actions[btn.dataset.do]) return;
  event.preventDefault();
  guard(() => actions[btn.dataset.do](btn.dataset.key, btn), btn);
});
export function bindForm(selector, fn) {
  const form = $(selector);
  form.onsubmit = (e) => {
    e.preventDefault();
    guard(fn, e.submitter || form.querySelector('button[type="submit"]'));
  };
}
export function submit(label, form, ico = "check") {
  return `<button type="submit" form="${form}" class="btn primary">${icon(ico)}${h(label)}</button>`;
}
export const empty = (title, text, iconKey = "layers") =>
  `<div class="empty">${boxIcon(iconKey)}<h3>${h(title)}</h3><p>${h(text)}</p></div>`;
export function displayError(el, error) {
  el.innerHTML = hint(error.message || t("Request failed", "请求失败"), "warn");
}

on("doctor", async () => {
  const report = await api("doctor");
  const labels = {
    storage: t("Free space", "可用磁盘"),
    private_directory: t("Profile", "配置目录"),
    model_cli: t("Agents", "模型工具"),
    ollama: "Ollama",
    tools: t("Tools", "本地工具"),
    interfaces: t("Network", "网络接口"),
    worker_tls: t("Certificate", "证书"),
    database: t("Database", "数据库"),
    hub: t("Hub", "总控"),
    identity: t("Worker identity", "设备身份"),
    queue: t("Queue", "任务队列"),
  };
  const body = `<p>${h(report.os)} · ${h(report.arch)} · Python ${h(report.python)}</p>
 <div class="diagnostics">${report.checks.map((item) => `<div>${boxIcon(item.status === "ok" ? "check" : item.status === "info" ? "info" : "alert", item.status === "ok" ? "green" : item.status === "info" ? "indigo" : "orange")}<div><b>${h(labels[item.check] || item.check)}</b><p>${h(item.detail)}</p></div></div>`).join("")}</div>`;
  dialog(
    t("Diagnostics", "诊断结果"),
    body,
    button(t("Export report", "导出报告"), "export-doctor", "download") +
      button(t("Close", "关闭"), "close", "check", "primary"),
  );
  on("export-doctor", () =>
    download(
      "loomfleet-health.json",
      new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
    ),
  );
});

export function agentFields(config) {
  const native = !config.custom?.includes("opencode");
  const openCode = native && config.detected.includes("opencode");
  const options = [
    ...new Set([...config.detected, ...config.allowed, "ollama"]),
  ];
  const label = (key) =>
    key === "ollama"
      ? t("Ollama · local", "Ollama · 本机")
      : key === "opencode" && native
        ? "OpenCode"
        : key;
  return `<fieldset><legend>${t("Allow model access", "允许模型调用")}</legend>
    <div class="choices">${options.map((key) => `<label class="check"><input type="checkbox" name="allow" value="${h(key)}" ${config.allowed.includes(key) ? "checked" : ""}>${h(label(key))}</label>`).join("")}</div>
    <label><input type="checkbox" id="delegate-search" ${config.delegate_search ? "checked" : ""}> ${t("Let the hub enable public web search", "允许总控按 Agent 开启公开网页搜索")}</label>
    <div class="model-picker">${field(t("Installed Ollama model", "本机已安装的 Ollama 模型"), "ollama", `<input id="ollama" maxlength="160" value="${h(config.model)}" placeholder="model:tag">`)}
    ${button(t("Find models", "查看本机模型"), "local-models", "search")}</div>
    ${openCode ? field(t("OpenCode model (optional)", "OpenCode 模型（可选）"), "opencode-model", `<input id="opencode-model" maxlength="241" value="${h(config.opencode_model || "")}" placeholder="provider/model" spellcheck="false" autocomplete="off">`, t("Leave blank for the local default. Each task uses a fresh session with this computer’s OpenCode account.", "留空使用本机默认模型。每次任务使用这台电脑的 OpenCode 账号开启新会话。")) : native ? `<small>${t("To use OpenCode, install the CLI on this computer and reopen settings.", "需要 OpenCode 时，请在这台电脑安装命令行版，再重新打开设置。")}</small>` : ""}
    </fieldset>
    ${field(t("Agent timeout (seconds)", "Agent 执行时限（秒）"), "agent-seconds", `<input id="agent-seconds" type="number" min="0" max="2147483647" required value="${h(config.agent_seconds ?? 720)}">`, t("0 disables the local deadline. Account charges can continue.", "0 表示不设本机执行时限，可能持续产生费用。"))}
    ${field(t("File tool input (MiB)", "文件工具输入上限（MiB）"), "file-tool-input", `<input id="file-tool-input" type="number" min="1" max="8192" required value="${h(config.max_input_mib ?? 8192)}">`)}
    ${hint(t("Enable only trusted adapters. Providers may receive selected data and charge your account. Login is not checked.", "只启用可信适配器。服务商可能收到所选数据并产生费用。检测工具不会检查登录状态。"), "warn")}`;
}

on("local-models", async () => {
  let info;
  try {
    info = await api("local_models");
  } catch (error) {
    throw new Error(
      t(
        "Open Ollama on this computer, then try again.",
        "请在本机启动 Ollama，再重试。",
      ) +
        " " +
        error.message,
    );
  }
  if (!info.models.length)
    throw new Error(
      t(
        "No local models found. Install a local model in Ollama first.",
        "未找到已安装的本地模型，请先在 Ollama 中安装。",
      ),
    );
  const picker = dialog(
    t("Choose an installed model", "选择本地模型"),
    `<div class="stack">
  <p>${t("This list comes from Ollama on this computer. To use a model, enable the Ollama checkbox and save.", "列表来自此电脑上的 Ollama。要实际调用模型，还需勾选 Ollama 并保存。")}</p>
  ${field(t("Model", "模型"), "model-choice", `<select id="model-choice">${info.models.map((k) => option(k, k, k === $("#ollama").value)).join("")}</select>`)}
  </div>`,
    button(t("Cancel", "取消"), "close") +
      button(t("Select", "选择"), "set-model", "check", "primary"),
    "overlay",
    "narrow",
  );
  on("set-model", () => {
    $("#ollama").value = $("#model-choice").value;
    picker.close();
    $("#ollama").focus();
  });
});
