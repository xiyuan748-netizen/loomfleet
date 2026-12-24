// Everything in this client, including its icons and labels, is served locally.
export const $ = (s) => document.querySelector(s);
export const all = (s) => Array.from(document.querySelectorAll(s));
const params = new URLSearchParams(location.search);
const pref = params.has("zh")
  ? "zh"
  : params.has("en")
    ? "en"
    : localStorage.getItem("lang") || navigator.language;
export const zh = pref.startsWith("zh");
export const t = (english, chinese) => (zh ? chinese : english);
export const lang = zh ? "zh-CN" : "en";
document.documentElement.lang = lang;
$(".skip").textContent = t("Skip to content", "跳到主要内容");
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
export const h = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (ch) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        ch
      ],
  );
export const maybe = (condition, markup) => (condition ? markup : "");
export const stem = (path) =>
  String(path || "")
    .split(/[\\/]/)
    .filter(Boolean)
    .at(-1) || "—";
export const fmt = (n) => Number(n || 0).toLocaleString(lang);
export function bytes(value = 0) {
  let n = Number(value);
  const sizes = ["B", "KiB", "MiB", "GiB", "TiB"];
  let unit = 0;
  while (n >= 1024 && unit < sizes.length - 1) {
    n /= 1024;
    unit++;
  }
  return (
    n.toLocaleString(lang, { maximumFractionDigits: 1 }) + " " + sizes[unit]
  );
}
export function timestamp(ts, short = false) {
  if (!ts) return t("Never", "从未连接");
  const d = new Date(ts * 1000);
  const today = d.toDateString() === new Date().toDateString();
  return new Intl.DateTimeFormat(lang, {
    ...(!short || !today ? { month: "short", day: "numeric" } : {}),
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(d);
}
export const recipeNames = {
  "table-audit": [
    t("Check tables", "表格质检"),
    t(
      "Missing values, uneven rows and workbook structure",
      "查缺值、行宽异常和工作表结构",
    ),
    "table",
    /\.([xt]?sv|csv|xlsx|txt)$/i,
  ],
  lookup: [
    t("Look up rows", "查表与汇总"),
    t(
      "Select one CSV or TSV. Match a column value, count rows or sum amounts.",
      "选择一份 CSV 或 TSV，按列筛选、统计匹配行或求和。",
    ),
    "table",
    /\.(csv|tsv)$/i,
  ],
  editorial: [
    t("Review a document", "文稿初检"),
    t(
      "Repeated lines and unfinished notes in Word or text",
      "定位 Word 或文本中的重复行与待办",
    ),
    "note",
    /\.(docx|md|txt)$/i,
  ],
  duplicates: [
    t("Find duplicates", "素材查重"),
    t("Group identical files by content", "按内容识别完全重复的文件"),
    "copy",
    /.*/,
  ],
  inventory: [
    t("File inventory", "文件清单"),
    t("Sizes and SHA-256 for the selected files", "统计文件大小和内容指纹"),
    "box",
    /.*/,
  ],
  sources: [
    t("Collect references", "整理引用"),
    t(
      "Extract web links and DOI references without opening them",
      "离线提取网址与 DOI 引用",
    ),
    "link",
    /\.(docx|md|txt|csv|html)$/i,
  ],
  locales: [
    t("Compare translations", "翻译键对照"),
    t(
      "Spot missing keys across JSON dictionaries",
      "对照 JSON 字典，标出缺失的键",
    ),
    "language",
    /\.json$/i,
  ],
  syntax: [
    t("Check syntax", "语法检查"),
    t(
      "Parse Python and JSON without running code",
      "检查 Python 和 JSON，不执行文件",
    ),
    "code",
    /\.(py|json)$/i,
  ],
};
export const recipe = (name) => recipeNames[name]?.[0] || String(name || "");
export const modes = {
  recipe: t("Local tool", "本地工具"),
  probe: t("Connection check", "连接检查"),
  team: t("Agent team", "多 Agent 协作"),
  single: t("Single assignment", "单项任务"),
  report: t("Analysis only", "仅分析"),
  proposal: t("Proposed change", "修改提案"),
};
export const stateNames = {
  working: t("In progress", "进行中"),
  queue: t("Queued", "排队中"),
  waiting: t("Waiting", "等待中"),
  busy: t("Running", "执行中"),
  ready: t("Review", "待确认"),
  done: t("Completed", "已完成"),
  cancelled: t("Cancelled", "已取消"),
  failed: t("Failed", "失败"),
  merging: t("Applying", "写入中"),
};
export const jobNames = {
  plan: t("Plan", "拆分"),
  work: t("Assignment", "执行"),
  help: t("Peer assistance", "协助"),
  review: t("Review", "复核"),
  repair: t("Revision", "返修"),
  recipe: t("Tool", "工具"),
  probe: t("Connection check", "连接检查"),
};
export const goals = (r) =>
  r.sample ? t("Sample order check", "示例订单质检") : r.goal;
export const status = (r) =>
  r.reverted
    ? t("Undone", "已撤销")
    : r.merged && r.status === "done"
      ? t("Applied", "已写入")
      : r.status === "merging" && r.error
        ? t("Needs attention", "需处理")
        : stateNames[r.status] || r.status;
export function reason(j) {
  if (!j?.reason) return "";
  const why = {
    fleet_paused: t(
      "Resume the queue to dispatch this work.",
      "队列已暂停，恢复后继续派单。",
    ),
    retry_delay: t(
      "Retrying shortly after a failed attempt.",
      "上次尝试失败，稍后自动重试。",
    ),
    daily_limit:
      ctx.board?.cap === 0
        ? t(
            "Model dispatch is paused. Resume it under Settings.",
            "模型派发已暂停，请在设置中恢复。",
          )
        : t(
            "Daily model limit reached. Adjust it in settings or wait for tomorrow.",
            "今日模型调用已达上限，可到设置中调整或等到明天。",
          ),
    no_workers: t(
      "Invite a worker or change the selected group.",
      "当前没有可用设备，请邀请设备或调整范围。",
    ),
    offline: t(
      "Waiting for a selected worker to reconnect.",
      "等待所选设备重新上线。",
    ),
    worker_paused: t(
      "Resume a selected worker to receive this job.",
      "所选设备已暂停，请在设备页恢复接单。",
    ),
    missing_tool: t(
      "No selected worker offers this tool.",
      "所选设备尚未配置此工具。",
    ),
    missing_skill: t(
      "Waiting for an enabled worker with this skill.",
      "等待具备所需技能的设备。",
    ),
    missing_model: t(
      "Enable a compatible agent on a selected worker.",
      "请在所选设备上启用匹配的 Agent。",
    ),
    busy: t(
      "All eligible workers are occupied.",
      "匹配的设备正在执行其他任务。",
    ),
    dispatching: t(
      "Waiting for a worker to pick up this job.",
      "等待设备领取任务。",
    ),
  };
  return (
    (why[j.reason] || j.reason) +
    (["missing_tool", "missing_skill", "missing_model"].includes(j.reason) &&
    j.requirement !== "auto" &&
    j.requirement
      ? " · " + j.requirement
      : "")
  );
}

const paths = {
  home: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  tasks: "M9 6h12M9 12h12M9 18h12M3 6h1M3 12h1M3 18h1",
  devices:
    "M4 4h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1 M12 16v4 M8 20h8",
  settings:
    "M4 7h10M18 7h2M4 17h3M11 17h9M18 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M11 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
  folder:
    "M3 8V5a1 1 0 0 1 1-1h5l2 2h9a1 1 0 0 1 1 1v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8h18",
  file: "M6 3h8l4 4v14H6z M14 3v5h4M9 12h6M9 16h4",
  table: "M4 4h16v16H4z M4 9h16M4 14h16M10 9v11",
  note: "M14 4H5v16h14v-8M9 15l.5-3L18 3l3 3-9 8.5z",
  copy: "M9 9h11v11H9zM5 15H3V3h12v2",
  box: "m12 3 9 5v9l-9 5-9-5V8zM3 8l9 5 9-5M12 13v9M7 6l9 5",
  link: "m10 13 4-4M8 10l-3 3a4 4 0 0 0 6 6l3-3M16 14l3-3a4 4 0 1 0-6-6l-3 3",
  language:
    "M3 5h12M8 3v2M5 9c1 3 4 5 7 6M13 5c-1 6-5 10-10 12M12 21l4-11h1l4 11M14 17h5",
  code: "m8 7-5 5 5 5M16 7l5 5-5 5M14 4l-4 16",
  plus: "M5 12h14M12 5v14",
  right: "m10 6 6 6-6 6",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  up: "m7 17 10-10M7 7h10v10",
  down: "m6 9 6 6 6-6",
  x: "m6 6 12 12M6 18 18 6",
  run: "m7 4 13 8-13 8z",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2",
  check: "m4 12 5 5 11-11",
  verified: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M8 12l3 3 5-6",
  pulse: "M2 12h5l3-8 4 16 3-8h5",
  pause: "M8 5v14M16 5v14",
  moon: "M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11z",
  sun: "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.4 1.4M5 19l1.4-1.4M19 5l-1.4 1.4M19 19l-1.4-1.4",
  send: "M3 11 21 3l-8 18-2-8zM11 13 21 3",
  refresh: "M20 5v6h-6M4 19v-6h6M20 11a8 8 0 0 0-14-4M4 13a8 8 0 0 0 14 4",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
  spark:
    "M11 4c-1 6-2 7-8 8 6 1 7 2 8 8 1-6 2-7 8-8-6-1-7-2-8-8M19 2v5M16.5 4.5h5",
  download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  lock: "M5 11h14v10H5z M8 11V7a4 4 0 0 1 8 0v4M12 15v2",
  info: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5M12 7v.5",
  alert: "M12 3 2 20h20L12 3ZM12 9v4M12 16v.3",
  undo: "M4 10h11a5 5 0 1 1 0 10H9M9 5l-5 5 5 5",
  layers: "m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5",
  team: "M12 8a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0M2 20v-2a5 5 0 0 1 5-5h3a5 5 0 0 1 5 5v2M16 5a3 3 0 0 1 0 6M18 14a5 5 0 0 1 4 5v1",
};
export const icon = (key, size = 18) =>
  `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[key] || paths.file}"/></svg>`;
export function button(
  label,
  action,
  ico = "",
  cls = "",
  key = "",
  attrs = "",
) {
  return `<button type="button" class="btn ${cls}" data-do="${h(action)}" data-key="${h(key)}" ${attrs}>${ico ? icon(ico) : ""}${h(label)}</button>`;
}
export const iconBtn = (label, action, ico, key = "") =>
  `<button type="button" title="${h(label)}" aria-label="${h(label)}" class="btn ghost icon" data-do="${h(action)}" data-key="${h(key)}">${icon(ico)}</button>`;
export const chip = (r) =>
  `<span class="chip ${h(r.status)}"><i></i>${h(status(r))}</span>`;
export const boxIcon = (key, color = "indigo") =>
  `<span class="box-icon ${color}">${icon(key, 20)}</span>`;
export const option = (key, value, selected = false) =>
  `<option value="${h(key)}"${selected ? " selected" : ""}>${h(value)}</option>`;
export const hint = (message, type = "info") =>
  `<div class="hint ${type}">${icon(type === "warn" ? "alert" : "info")}<span>${h(message)}</span></div>`;
export const field = (label, id, markup, note = "") =>
  `<div class="field"><label for="${id}">${h(label)}</label>${markup}${note ? `<small>${h(note)}</small>` : ""}</div>`;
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
  const el = dialog(
    title,
    `<p>${h(message)}</p>`,
    button(t("Cancel", "取消"), "close") +
      button(confirm, "accept", "", danger ? "danger" : "primary"),
    "confirm",
    "narrow",
  );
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
  const options = [
    ...new Set([...config.detected, ...config.allowed, "ollama"]),
  ];
  const label = (key) =>
    key === "ollama" ? t("Ollama · local", "Ollama · 本机") : key;
  return `<fieldset><legend>${t("Allow model access", "允许模型调用")}</legend>
    <div class="choices">${options.map((key) => `<label class="check"><input type="checkbox" name="allow" value="${h(key)}" ${config.allowed.includes(key) ? "checked" : ""}>${h(label(key))}</label>`).join("")}</div>
    <div class="model-picker">${field(t("Installed Ollama model", "本机已安装的 Ollama 模型"), "ollama", `<input id="ollama" maxlength="160" value="${h(config.model)}" placeholder="model:tag">`)}
    ${button(t("Find models", "查看本机模型"), "local-models", "search")}</div>
    </fieldset>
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
