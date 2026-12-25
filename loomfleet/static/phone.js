import {
  $,
  all,
  boxIcon,
  button,
  chip,
  displayPolicy,
  field,
  goals,
  h,
  hint,
  icon,
  iconBtn,
  jobNames,
  maybe,
  modes,
  option,
  queueMessage,
  recipe,
  recipeNames,
  stateNames,
  t,
  timestamp,
  zh,
} from "./ui.js";

const main = $("#content");
const nav = $("#tabs");
const status = $("#signal");
const choice = $("#choice");
const preference = matchMedia("(prefers-color-scheme: dark)");
const appearance = () =>
  (document.documentElement.dataset.theme = preference.matches
    ? "dark"
    : "light");
appearance();
preference.addEventListener("change", appearance);
const random = (n) =>
  Array.from(crypto.getRandomValues(new Uint8Array(n)), (x) =>
    x.toString(16).padStart(2, "0"),
  ).join("");
// This random value binds the HttpOnly cookie to one HTTPS origin, including its port.
const bindingName = "loomfleet-browser";
let binding = localStorage.getItem(bindingName);
if (!binding || !/^[a-f0-9]{64}$/.test(binding)) {
  binding = random(32);
  localStorage.setItem(bindingName, binding);
}
const messages = {
  unpaired: t(
    "This phone is disconnected. Pair again on your computer.",
    "此手机已断开，请在电脑上重新配对。",
  ),
  closed: t(
    "Open Phone control on your computer and start a new pairing.",
    "请在电脑工作台打开「手机控制」，重新开启配对。",
  ),
  busy: t("The hub is busy. Try again shortly.", "总控正在忙，请稍后重试。"),
  invalid: t(
    "Check your selections. A file may have changed or be too large.",
    "请检查选项，文件可能已更改或过大。",
  ),
  denied: t(
    "Outside this phone's permissions. Check access on the hub.",
    "超出本次授权，请在总控检查权限。",
  ),
  workers: t("Select an approved worker.", "请选择已授权的设备。"),
  files: t("Choose a compatible shared file.", "请选择格式匹配的授权文件。"),
  size: t(
    "Choose fewer files or shorten your request.",
    "请选择更少的文件或缩短请求。",
  ),
  goal: t("Describe the task first.", "请先说明任务目标。"),
  agent: t(
    "Select a computer with an approved Agent.",
    "请选择有已授权 Agent 的电脑。",
  ),
  name: t("Enter a short name for your phone.", "请填写简短的手机名称。"),
  finished: t("Task has already ended.", "任务已结束。"),
  connected: t(
    "This browser is already paired. Refresh this page.",
    "此浏览器已配对，请刷新页面。",
  ),
  duplicate: t(
    "This request changed. Check recent tasks before trying again.",
    "请求内容已改变，请先检查任务列表。",
  ),
  offline: t(
    "Cannot reach the hub. Check your network and the hub's phone access.",
    "无法连接总控，请检查网络和电脑上的手机控制。",
  ),
};
const titles = {
  home: t("Tasks", "任务"),
  create: t("New task", "新建任务"),
  devices: t("Workers", "设备"),
  detail: t("Task details", "任务详情"),
  pair: t("Phone control", "手机控制"),
};
let state = null,
  view = "pair",
  task = "",
  offset = 0,
  timer,
  generation = 0,
  isBusy = false;
let draft = null,
  requested = false,
  pendingCode = "",
  previewId = 0;
let historyReady = false;
const entries = () => Object.entries(state.nodes);
const label = (uid) => {
  const n = state.nodes[uid];
  if (!n) return t("Worker", "执行设备");
  const dup = entries().some(([id, v]) => uid !== id && v.name === n.name);
  return n.name + (dup ? " · " + uid.slice(-5) : "");
};
const workerState = (n) =>
  n.paused
    ? t("Paused", "已暂停")
    : !n.online
      ? t("Offline", "离线")
      : n.busy
        ? t("Busy", "忙碌")
        : t("Available", "空闲");
const kind = (r) =>
  r.mode === "recipe" ? recipe(r.recipe) : modes[r.mode] || r.mode;
const figure = (r) =>
  recipeNames[r.recipe]?.[2] ||
  (r.mode === "probe" ? "pulse" : r.mode === "team" ? "team" : "file");
const replace = (el, html) => {
  if (el._html === html) return;
  const old = el.contains(document.activeElement)
    ? document.activeElement
    : null;
  el.innerHTML = html;
  el._html = html;
  if (old?.dataset.do)
    Array.from(el.querySelectorAll("[data-do]"))
      .find(
        (b) =>
          b.dataset.do === old.dataset.do && b.dataset.key === old.dataset.key,
      )
      ?.focus({ preventScroll: true });
};
function notify(text) {
  const el = $("#notice");
  clearTimeout(el.expiry);
  el.textContent = text;
  el.hidden = false;
  el.expiry = setTimeout(() => (el.hidden = true), 7000);
}
function confirmAction(title, text, yes, danger = false) {
  choice.innerHTML = `<div class="dialog-body"><h2 id="choice-title">${h(title)}</h2><p>${h(text)}</p></div><div class="dialog-actions">${button(t("Back", "返回"), "no")}${button(yes, "yes", "", danger ? "danger" : "primary")}</div>`;
  choice.returnValue = "";
  choice.querySelector('[data-do="no"]').onclick = () => choice.close("no");
  choice.querySelector('[data-do="yes"]').onclick = () => choice.close("yes");
  choice.showModal();
  return new Promise((resolve) =>
    choice.addEventListener(
      "close",
      () => resolve(choice.returnValue === "yes"),
      { once: true },
    ),
  );
}
async function api(op, data = {}) {
  // The APK installs its in-memory, authenticated data channel before
  // importing this module. Regular HTTPS pages never load the Android code.
  if (globalThis.loomfleetDirect)
    return globalThis.loomfleetDirect.request(op, data);
  let result;
  const controller = new AbortController();
  const deadline = setTimeout(
    () => controller.abort(),
    op === "start" ? 90000 : 14000,
  );
  try {
    const response = await fetch("/phone", {
      method: "POST",
      cache: "no-store",
      redirect: "error",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-Loomfleet-Phone": binding,
      },
      body: JSON.stringify({ ...data, op }),
      signal: controller.signal,
    });
    result = await response.json();
  } catch {
    throw new Error("offline");
  } finally {
    clearTimeout(deadline);
  }
  if (result.error) throw new Error(result.error);
  return result;
}
function top() {
  const back = view === "create" || view === "detail";
  const identity = `<div class="phone-brand"><img src="/mark.svg" width="32" height="32" alt="">Loomfleet</div>`;
  replace(
    $("#bar"),
    `${back ? iconBtn(t("Back", "返回"), "back", "back") : identity}${back ? `<b>${titles[view]}</b>` : ""}
    <div class="actions">${maybe(state && !back, `<span class="live"><i></i>${t("Connected", "已连接")}</span>`)}
    ${back ? iconBtn(t("Refresh", "刷新"), "sync", "refresh") : button(t("中文", "EN"), "language", "", "ghost lang")}</div>`,
  );
  document.title = titles[view] + " · Loomfleet";
  nav.hidden = !state || back;
  if (!nav.hidden) {
    nav.setAttribute("aria-label", t("Main", "主导航"));
    replace(
      nav,
      ["home", "create", "devices"]
        .map(
          (page, i) =>
            `<button type="button" data-do="${page}" ${page === view ? 'aria-current="page"' : ""}><span>${icon(["tasks", "plus", "devices"][i], 22)}</span>${titles[page]}</button>`,
        )
        .join(""),
    );
  }
}
function pairPage(code = "", remaining = 0, reason = "") {
  state = null;
  task = "";
  offset = 0;
  draft = null;
  pendingCode = code;
  if (choice.open) choice.close();
  view = "pair";
  top();
  main.setAttribute("aria-busy", "false");
  if (code) {
    replace(
      main,
      `<section class="pair-page"><div class="link-graphic">${boxIcon("phone")}<i></i>${boxIcon("devices", "teal")}</div>
    <h1>${t("Enter this code on your computer", "在电脑上输入配对码")}</h1>
    <p>${t("In Phone control, choose your permissions and connect this phone.", "在电脑的「手机控制」中选择权限，然后点「连接手机」。")}</p>
    <div class="otp" id="otp">${h(code.slice(0, 4))} ${h(code.slice(4))}</div>
    <div class="waiting" role="status"><span class="spinner"></span>${t("Waiting for approval", "等待电脑确认")}<span id="seconds"></span></div>
    ${button(t("Cancel", "取消配对"), "leave", "", "ghost")}</section>`,
    );
    $("#seconds").textContent = " · " + Math.max(0, remaining) + " s";
  } else {
    replace(
      main,
      `<section class="pair-page">
    <div class="link-graphic">${boxIcon("phone")}<i></i>${boxIcon("devices", "teal")}</div>
    <h1>${t("Connect to your hub", "连接电脑总控")}</h1>
    <p>${t("Send tasks and check results here. Your computers run the Agents.", "在手机派单、跟进和查看结果。Agent 由电脑运行，手机无需安装。")}</p>
    ${reason ? hint(reason, "warn") : ""}
    <form id="join" class="form">
    ${field(t("Phone name", "手机名称"), "phone-name", `<input id="phone-name" maxlength="40" required autocomplete="off" value="${t("My phone", "我的手机")}">`)}
    <button type="submit" class="btn primary">${icon("phone")}${t("Get pairing code", "获取配对码")}</button>
    </form>
    <small>${t("Only request a code if you opened pairing on your own computer.", "仅在自己电脑上开启配对后操作。")}<br>${h(location.host)}</small></section>`,
    );
    $("#join").onsubmit = (e) => {
      e.preventDefault();
      action(async () => {
        const result = await api("pair", {
          name: $("#phone-name").value.trim(),
        });
        requested = true;
        pairPage(result.code, result.remaining);
      }, e.submitter);
    };
  }
}
function row(r) {
  return `<button type="button" data-do="detail" data-key="${h(r.id)}" class="work-item">
  ${boxIcon(figure(r), r.mode === "recipe" ? "teal" : "indigo")}
  <span class="row-copy"><b>${h(goals(r))}</b><small>${h(kind(r))} · ${h(timestamp(r.created, true))}</small></span>
  ${chip(r)}</button>`;
}
function home() {
  const workers = entries();
  const online = workers.filter(([, n]) => n.online).length;
  const title = state.project || t("My computers", "我的电脑");
  const start = t("Run a sample", "跑个示例");
  const primary = state.models
    ? ["report", t("Ask Agent", "问 Agent"), "spark"]
    : ["probe", t("Check link", "检查连接"), "pulse"];
  const tools = state.files.length
    ? ["tools", t("Local tools", "本地工具"), "layers"]
    : ["sample", start, "table"];
  return `<div class="hub-overview">
    <div class="between"><div><div class="eyebrow">${icon("folder", 15)}${h(title)}</div><h1>${online} <span>/ ${workers.length}</span> ${t("online", "台在线")}</h1></div>
    <button type="button" class="device-art" data-do="devices" aria-label="${t("View workers", "查看设备")}">
    ${icon("wifi", 22)}<span>${(workers.slice(0, 3).length ? workers.slice(0, 3) : [["", {}]]).map(([, n]) => `<i class="${n.online ? "up" : ""}">${icon("devices", 22)}</i>`).join("")}</span></button></div>
    <div class="shortcuts">${[primary, tools].map(([key, name, ico]) => button(name, "create", ico, "quick-action", key)).join("")}</div>
  </div>
  ${maybe(state.trusted && globalThis.loomfleetDirect?.storageFailed, hint(t("Could not save a sign-in key. This session still works. Revoke trust on the computer and pair again.", "未能在本机保存登录密钥。本次连接可继续使用，请在电脑撤销信任后重新配对。"), "warn"))}
  ${maybe(state.paused, hint(t("The hub paused dispatch. New tasks will wait.", "电脑总控已暂停派发。新任务会排队。"), "warn"))}
  <section class="phone-history"><div class="between"><h2>${state.manage ? t("Project tasks", "项目任务") : t("My tasks", "我的任务")}</h2>${iconBtn(t("Refresh", "刷新"), "sync", "refresh")}</div>
  ${state.runs.length ? `<div class="work-list">${state.runs.map(row).join("")}</div>` : `<div class="empty-work">${boxIcon("tasks", "teal")}<h3>${t("Ready for your first task", "可以开始派单了")}</h3><p>${t("Try a sample order check. It uses no project data or model steps.", "先用示例订单试跑，无需项目文件，不消耗模型额度。")}</p>${button(t("Check sample orders", "检查示例订单"), "create", "run", "primary", "sample")}</div>`}
  ${maybe(offset || state.more, `<div class="between pager">${button(t("Previous", "上一页"), "page", "back", "", "-20", offset ? "" : "disabled")}${button(t("Next", "下一页"), "page", "arrow", "", "20", state.more ? "" : "disabled")}</div>`)}
  </section>
  <p class="footnote">${icon("lock", 14)}${state.manage ? t("Current project only", "仅限当前项目") : t("Tasks sent during this phone session only", "只显示本次手机连接发出的任务")}</p>`;
}
function devices() {
  const limits = state.budget;
  return `<section><h1>${t("Workers", "执行设备")}</h1><p>${t("Choose a computer to send work directly.", "选择一台电脑，直接派发任务。")}</p></section>
  <div class="work-list">${
    entries()
      .map(
        ([
          uid,
          n,
        ]) => `<button class="work-item" data-do="target" data-key="${h(uid)}">
  <span class="pc ${n.online && !n.paused ? "online" : ""}">${icon("devices", 22)}<i></i></span>
  <span class="row-copy"><b>${h(label(uid))}</b><small>${h([n.os === "Darwin" ? "macOS" : n.os, displayPolicy(n), ...n.engines].filter(Boolean).join(" · ") || t("Local tools", "本地工具"))}</small></span>
  <span class="node-state">${workerState(n)}</span>${icon("right", 16)}</button>`,
      )
      .join("") ||
    hint(
      t("No remaining workers in this grant.", "本次授权范围内已无可用设备。"),
    )
  }</div>
  <section class="permissions"><h2>${t("Phone access", "手机权限")}</h2>
  <dl>${[
    [t("Device", "本机"), state.name],
    [
      t("Access ends", "到期时间"),
      state.trusted
        ? t("On revocation or project change", "撤销信任或切换项目时")
        : state.expires === null
          ? t("On disconnect or hub restart", "断开或重启总控时")
          : timestamp(state.expires),
    ],
    [t("Shared files", "授权文件"), String(state.files.length)],
    [
      t("Task scope", "可控任务"),
      state.manage
        ? t("This project", "当前项目")
        : t("This session", "本次连接"),
    ],
    [
      t("Agent tasks", "调用 Agent"),
      state.models ? t("Allowed", "已允许") : t("Off", "未开启"),
    ],
    ...(limits
      ? [
          [
            t("Model steps today", "今日计入额度"),
            String(limits.counted) +
              " / " +
              (limits.limit ?? t("Unlimited", "不限")),
          ],
        ]
      : []),
  ]
    .map(([key, v]) => `<div><dt>${key}</dt><dd>${h(v)}</dd></div>`)
    .join("")}</dl>
  <small>${t("Change permissions by pairing again on the hub.", "如需变更权限，请在电脑上重新配对。")}</small></section>
  ${button(state.trusted ? t("Forget this computer", "解除信任并断开") : t("Disconnect this phone", "断开此手机"), "leave", "logout", "text-danger wide")}`;
}

const freeModes = {
  sample: [
    t("Check sample orders", "示例订单质检"),
    t(
      "Four sample rows. No project files or model costs.",
      "检查四行示例数据，不使用项目文件和模型额度。",
    ),
  ],
  probe: [
    t("Check connection", "检查连接"),
    t(
      "Ask selected online computers to verify a test packet.",
      "让选中的在线设备验证测试包，检查回传。",
    ),
  ],
};
const paidModes = {
  report: [
    t("Ask an Agent", "问 Agent"),
    t(
      "Request a reviewed answer without changing files.",
      "回答问题并由 Agent 复核，不改文件。",
    ),
  ],
  team: [
    t("Agent team", "多 Agent 协作"),
    t(
      "Plan the work, split it across eligible computers and review the result.",
      "自动拆分任务，交给符合条件的电脑协作并复核。",
    ),
  ],
  single: [
    t("Single assignment", "单项任务"),
    t(
      "One task followed by an Agent review.",
      "执行一个任务，再由 Agent 复核。",
    ),
  ],
};
function optionsForPhone() {
  const tools = Object.fromEntries(
    Object.entries(recipeNames).filter(([, r]) =>
      state.files.some((f) => r[3].test(f.name)),
    ),
  );
  return { ...(state.models ? paidModes : {}), ...tools, ...freeModes };
}
const picked = (name) => all(`[name="${name}"]:checked`).map((n) => n.value);
function create(key = "", target = "") {
  const kinds = optionsForPhone();
  const firstTool = Object.keys(kinds).find((k) => recipeNames[k]);
  const which = key === "tools" ? firstTool : key;
  const mode = Object.hasOwn(kinds, which) ? which : Object.keys(kinds)[0];
  draft = {
    mode,
    target,
    choices: kinds,
    last: "",
    nonce: "",
    files: [],
    intent: "",
    selected: target ? [target] : entries().map(([id]) => id),
  };
  changeView("create");
}
function creator() {
  const d = draft;
  const paid = !!paidModes[d.mode];
  const local = recipeNames[d.mode];
  const hintText = d.choices[d.mode][1];
  const files = state.files.filter((f) =>
    paid ? f.text : local?.[3].test(f.name),
  );
  const singleFile = d.mode === "lookup";
  const recommended = paid
    ? t(
        "e.g. Summarize the risks in the brief and list three next actions.",
        "例如，总结这份资料中的风险，并给出三个可执行的建议。",
      )
    : t("Optional", "选填");
  const choices = entries()
    .map(
      ([
        id,
        n,
      ]) => `<label class="check node-check"><input type="checkbox" name="worker" value="${h(id)}" ${d.selected.includes(id) ? "checked" : ""}>
    <span class="row-copy"><b>${h(label(id))}</b><small>${h([workerState(n), ...n.engines].join(" · "))}</small></span></label>`,
    )
    .join("");
  return `<h1 class="visually-hidden">${titles.create}</h1><form class="new-work" id="composer">
   ${field(
     t("Task type", "任务类型"),
     "kind",
     `<select id="kind">${Object.entries(d.choices)
       .map(([k, [name]]) => option(k, name, k === d.mode))
       .join("")}</select>`,
     hintText,
   )}
   ${paid ? field(t("What should the computers do?", "想让电脑做什么？"), "goal", `<textarea id="goal" required rows="4" maxlength="6000" placeholder="${recommended}">${h(d.intent)}</textarea>`) : ""}
   ${
     files.length
       ? `<fieldset class="task-input"><legend>${t("Shared files", "授权文件")}${paid ? t(" · optional", " · 选填") : ""}</legend>
    <div class="pick-list">${files.map((f) => `<label class="check"><input type="${singleFile ? "radio" : "checkbox"}" name="file" ${d.files.includes(f.name) || (!paid && files.length === 1) ? "checked" : ""} value="${h(f.name)}"><span>${h(f.name)}</span></label>`).join("")}</div></fieldset>`
       : ""
   }
   ${maybe(singleFile, `<div id="lookup-fields"></div>`)}
   <fieldset class="task-input"><legend>${t("Send to", "执行设备")}</legend>
    <div class="pick-list">${choices || hint(t("No approved workers.", "没有已授权设备。"))}</div>
    <small>${d.mode === "probe" ? t("One check per online worker.", "每台在线设备各检查一次。") : d.mode === "team" ? t("The hub assigns steps within this group.", "总控会在所选设备中分配各个步骤。") : t("One compatible worker takes each step. Select just one to target it.", "每步由一台匹配设备领取。只选一台可定向派发。")}</small></fieldset>
    ${maybe(paid, `<div id="engine-field"></div>`)}
    <div id="dispatch-summary"></div>
    ${maybe(!state.files.length && !state.models, hint(t("For real files or Agent tasks, grant access on your computer when pairing.", "如需处理真实文件或调用 Agent，请在电脑配对时勾选对应权限。")))}
    <div class="send-actions"><button type="submit" class="btn primary wide" id="send">${icon("send")}${t("Send task", "发送任务")}</button></div>
  </form>`;
}
function explain() {
  const workers = picked("worker")
    .map((id) => state.nodes[id])
    .filter(Boolean);
  const kind = draft.mode;
  const paid = !!paidModes[kind];
  const engines = [...new Set(workers.flatMap((n) => n.engines))];
  if (paid) {
    const engine = $("#engine")?.value || "auto";
    $("#engine-field").innerHTML = field(
      t("Agent", "执行 Agent"),
      "engine",
      `<select id="engine">${option("auto", t("Automatic", "自动选择"))}${engines.map((k) => option(k, k, engine === k)).join("")}</select>`,
    );
  }
  const r = kind === "sample" ? "table-audit" : kind;
  const usable = workers.filter((n) =>
    paid ? n.engines.length : r === "probe" || n.recipes.includes(r),
  );
  const tips = [];
  if (!workers.length) tips.push(messages.workers);
  else if (!usable.length)
    tips.push(
      paid
        ? messages.agent
        : t(
            "This worker does not currently offer the tool.",
            "所选设备暂未提供对应工具。",
          ),
    );
  else if (state.paused || !usable.some((n) => n.online && !n.paused))
    tips.push(
      t(
        "This task will wait for an available worker.",
        "任务将排队等待可用设备。",
      ),
    );
  if (paid) {
    if (!state.budget.remaining && state.budget.remaining !== null)
      tips.push(
        t(
          "The hub limit can delay dispatch. Check it on the computer.",
          "总控额度可能影响派发，请在电脑上核对。",
        ),
      );
    tips.push(
      state.autonomous
        ? t(
            "The hub applies approved changes automatically. Review and repair can incur model charges.",
            "总控将在复核通过后自动合并。复核和修正可能产生模型费用。",
          )
        : t(
            "A task can use several model steps. Approval to write files stays on the computer.",
            "任务可能使用多个模型步骤，文件写入仍需在电脑上确认。",
          ),
    );
  }
  $("#dispatch-summary").innerHTML = tips.length
    ? hint(tips.join(" "), paid ? "warn" : "info")
    : "";
  $("#send").disabled = !workers.length || (paid && !engines.length);
}
async function columns() {
  const area = $("#lookup-fields");
  if (!area) return;
  const path = picked("file")[0];
  area.dataset.file = path || "";
  area.textContent = path
    ? t("Loading columns…", "读取列名中…")
    : t("Choose one CSV or TSV.", "请选择一张 CSV 或 TSV 表。");
  if (!path) return;
  try {
    const data = await api("columns", { path });
    if (area.isConnected && area.dataset.file === path) {
      area.innerHTML = [
        field(
          t("Match column", "筛选列"),
          "where",
          `<select id="where">${data.columns.map((k) => option(k, k)).join("")}</select>`,
        ),
        field(
          t("Equals", "等于"),
          "equals",
          `<input id="equals" maxlength="500" autocomplete="off" placeholder="${t("Exact value", "准确值")}">`,
        ),
        field(
          t("Return column", "返回列"),
          "column",
          `<select id="column">${data.columns.map((k, i) => option(k, k, i === 1)).join("")}</select>`,
        ),
        `<label class="check"><input id="sum" type="checkbox">${t("Sum matching numbers", "汇总匹配的数值")}</label>`,
      ].join("");
    }
  } catch (e) {
    if (area.isConnected && area.dataset.file === path)
      area.textContent = messages[e.message] || messages.invalid;
  }
}
function bindCreator() {
  const form = $("#composer");
  $("#kind").onchange = (e) => {
    draft.intent = $("#goal")?.value ?? draft.intent;
    draft.files = picked("file");
    draft.selected = picked("worker");
    draft.mode = e.target.value;
    replace(main, creator());
    bindCreator();
    $("#kind").focus();
  };
  for (const el of all('[name="worker"]')) el.onchange = explain;
  for (const el of all('[name="file"]')) el.onchange = columns;
  explain();
  columns();
  form.onsubmit = (e) => {
    e.preventDefault();
    action(submit, e.submitter);
  };
}
async function submit() {
  const d = draft;
  const local = !!recipeNames[d.mode];
  const paid = !!paidModes[d.mode];
  const workers = picked("worker");
  if (!workers.length) throw new Error("workers");
  const req = { mode: local ? "recipe" : d.mode, workers };
  if (local || paid) {
    req.files = picked("file");
    if (local && !req.files.length) throw new Error("files");
  }
  if (local) {
    req.recipe = d.mode;
    req.goal = recipe(d.mode) + " · " + req.files[0].slice(0, 140);
    if (d.mode === "lookup") {
      if (!$("#column")) throw new Error("files");
      req.lookup = [$("#where").value, $("#equals").value, $("#column").value];
      req.sum_values = $("#sum").checked;
    }
  }
  if (paid) {
    req.goal = $("#goal").value.trim();
    if (!req.goal) throw new Error("goal");
    req.engine = $("#engine").value;
    const msg = [
      req.engine === "auto"
        ? t("Automatic Agent", "自动选择 Agent")
        : req.engine,
      req.files.length + t(" shared files", " 个授权文件"),
      t(
        "Your configured adapters may send data to providers and incur costs, including review and retries.",
        "已配置的 Agent 可能将数据发送给服务商并产生费用，包括复核和重试。",
      ),
    ].join(" · ");
    if (
      !state.autonomous &&
      !(await confirmAction(
        t("Use the computer's Agent?", "调用电脑上的 Agent？"),
        msg,
        t("Send task", "确认派发"),
      ))
    )
      return;
    req.confirm_cost = true;
  }
  if (d !== draft) return;
  const signature = JSON.stringify(req);
  if (d.last !== signature) {
    d.nonce = random(16);
    d.last = signature;
  }
  const { id } = await api("start", { ...req, nonce: d.nonce });
  draft = null;
  offset = 0;
  changeView("detail", id);
}

function detail(r) {
  const working = r.status === "working";
  const outputs = [
    ...r.artifacts.map((name) => [name, false]),
    ...r.proposals.map((name) => [name, true]),
  ];
  const queue = r.jobs.find((j) => j.reason);
  const explain = queueMessage(queue, state.budget?.limit);
  const intro =
    r.status === "failed"
      ? hint(
          t(
            "The task failed. Check the details and retry from your hub.",
            "任务失败，请回到电脑查看详细原因并重试。",
          ),
          "warn",
        )
      : r.status === "ready"
        ? hint(
            t(
              "Review and apply this proposal on the hub computer. Your project has not changed.",
              "请回到总控电脑查看差异并决定是否写入。项目尚未改动。",
            ),
          )
        : r.merged && r.autonomous && !r.reverted
          ? hint(
              t(
                "Agent review passed and the hub applied the changes.",
                "Agent 复核通过，总控已自动合并。",
              ),
            )
          : working && explain
            ? hint(explain)
            : "";
  const review =
    r.review && r.review !== r.summary
      ? `<details><summary>${t("Review notes", "复核意见")}</summary><p class="answer">${h(r.review)}</p></details>`
      : "";
  const body =
    r.summary && r.mode !== "recipe" && r.mode !== "probe"
      ? `<section class="answer-card"><h2>${t("Answer", "任务结论")}</h2><p class="answer">${h(r.summary)}</p>${review}</section>`
      : "";
  const actions = [];
  if (working)
    actions.push(
      r.held
        ? button(t("Resume", "恢复任务"), "resume", "run", "primary")
        : button(t("Pause", "暂停任务"), "pause", "pause"),
    );
  if (working || r.status === "ready")
    actions.push(
      button(t("Cancel task", "取消任务"), "cancel", "x", "text-danger"),
    );
  if (r.status === "done" || r.status === "cancelled" || r.status === "failed")
    actions.push(
      button(t("All tasks", "返回任务"), "home", "tasks"),
      button(t("New task", "新建任务"), "create", "plus", "primary"),
    );
  const timeline = r.jobs
    .map(
      (
        j,
      ) => `<li><span class="step-dot ${h(j.status)}">${icon(j.status === "done" ? "check" : j.status === "busy" ? "pulse" : "clock", 16)}</span>
    <div><b>${h(jobNames[j.kind] || j.kind)}</b><small>${j.node ? h(label(j.node)) : t("Group", "设备组")}</small></div><span>${h(stateNames[j.status] || j.status)}</span></li>`,
    )
    .join("");
  return `<div class="task-meta"><div class="between"><span class="eyebrow">${icon(figure(r), 17)}${h(kind(r))}</span>${chip(r)}</div><h1>${h(goals(r))}</h1>
  <small>${h(timestamp(r.created))} · ${h(r.id)}</small></div>${intro}${body}
  ${
    outputs.length
      ? `<section class="answer-card"><div class="between"><h2>${t("Results", "交付结果")}</h2>${outputs.length === 1 ? `<small>${h(outputs[0][0])}</small>` : ""}</div>
  ${outputs.length > 1 ? `<select id="output" aria-label="${t("Choose output", "选择交付文件")}">${outputs.map(([name], i) => option(i, name)).join("")}</select>` : ""}
  <div id="preview" aria-live="polite"></div></section>`
      : ""
  }
  <section class="task-steps"><div class="between"><h2>${t("Progress", "执行进度")}</h2><small>${r.jobs.filter((j) => j.status === "done").length} / ${r.jobs.length}</small></div><ol>${timeline}</ol></section>
  ${maybe(actions.length, `<div class="work-actions">${actions.join("")}</div>`)}`;
}
function stat(label, value) {
  return `<div><small>${h(label)}</small><b>${h(value)}</b></div>`;
}
function formatReport(r, file, text) {
  const raw = `<pre class="report-text" tabindex="0">${h(text)}</pre>`;
  if (!file.endsWith(".json") || r.mode !== "recipe") return raw;
  try {
    const data = JSON.parse(text);
    let result = "";
    if (file === "lookup.json" && r.recipe === "lookup") {
      result = `<div class="phone-stats">${stat(t("Rows", "扫描行"), data.rows)}${stat(t("Matches", "匹配行"), data.matches)}
      ${data.sum !== null ? stat(t("Sum", "总和"), data.sum) : ""}</div>
      <p>${h(data.filter_column)} = ${h(data.equals)}</p>
      <div class="lookup-results">${data.preview.map((row) => `<div><small>${t("Line ", "第 ")}${h(row.line)}${t("", " 行")} · ${h(data.result_column)}</small><b>${h(row.value || t("(empty)", "（空）"))}${row.shortened ? "…" : ""}</b></div>`).join("")}</div>
      ${maybe(data.matches > data.preview.length, hint(t("Open the full matches on the computer.", "完整结果可在电脑查看。")))}`;
    } else if (file === "table-audit.json" && r.recipe === "table-audit") {
      result = Object.entries(data)
        .slice(0, 25)
        .map(([path, tables]) =>
          Object.entries(tables)
            .slice(0, 15)
            .map(([key, table]) => {
              if (!Array.isArray(table.empty_by_column)) return "";
              const missing = table.empty_by_column.reduce((a, b) => a + b, 0);
              const issues = table.empty_by_column
                .map((count, i) =>
                  count
                    ? `<p>${h(table.headers[i])} · ${t("Missing on line(s) ", "缺值行 ")}${h(table.empty_sample_lines[i].join(", "))}</p>`
                    : "",
                )
                .join("");
              return `<div class="table-result"><h3>${h(path)}${key === "data" ? "" : " · " + h(key)}</h3>
          <div class="phone-stats">${stat(t("Rows", "数据行"), table.rows)}${stat(t("Empty cells", "缺值"), missing)}${stat(t("Uneven", "行宽异常"), table.width_mismatch_count)}</div>
          ${issues}${table.width_mismatch_count ? `<p>${t("Uneven lines ", "行宽异常行 ")}${h(table.width_mismatch_lines_first_100.join(", "))}</p>` : ""}</div>`;
            })
            .join(""),
        )
        .join("");
    }
    return result
      ? result +
          `<details><summary>${t("Raw report", "原始报告")}</summary>${raw}</details>`
      : raw;
  } catch {
    return raw;
  }
}
async function preview(r) {
  const area = $("#preview");
  if (!area) return;
  const seq = ++previewId;
  const items = [...r.artifacts, ...r.proposals];
  const index = Number($("#output")?.value || 0);
  const path = items[index];
  area.textContent = t("Reading result…", "读取结果…");
  try {
    const data = await api("preview", {
      id: r.id,
      path,
      proposal: index >= r.artifacts.length,
    });
    if (area.isConnected && seq === previewId)
      area.innerHTML =
        data.kind === "text"
          ? formatReport(r, path, data.text)
          : hint(
              t(
                "Open large or binary files on your computer.",
                "请在电脑上查看大型文件或二进制结果。",
              ),
            );
  } catch (e) {
    if (area.isConnected && seq === previewId)
      area.textContent = messages[e.message] || messages.invalid;
  }
}
function render() {
  top();
  main.setAttribute("aria-busy", "false");
  if (view === "create") {
    if (!$("#composer")) {
      replace(main, creator());
      bindCreator();
    }
    return;
  }
  if (view === "detail") {
    if (state.detail?.id !== task) {
      replace(
        main,
        `<div class="loading"><span class="spinner"></span>${t("Getting progress…", "正在读取进度…")}</div>`,
      );
      return;
    }
    const page = detail(state.detail);
    if (main._html !== page) {
      const old = $("#output")?.value;
      replace(main, page);
      if ($("#output")) {
        if (old && $("option[value='" + old + "']")) $("#output").value = old;
        $("#output").onchange = () => preview(state.detail);
      }
      preview(state.detail);
    }
  } else replace(main, view === "devices" ? devices() : home());
}
function changeView(page, id = "", remember = true) {
  if (!state) return;
  if (remember && page !== view) {
    const mode = page === "detail" || page === "create";
    const old = view === "detail" || view === "create";
    const fn = mode && !old ? "pushState" : "replaceState";
    history[fn]({ page, id }, "", location.pathname + location.search);
    historyReady = true;
  }
  generation++;
  clearTimeout(timer);
  view = page;
  task = id;
  if (view !== "create") draft = null;
  main._html = "";
  render();
  window.scrollTo(0, 0);
  main.focus({ preventScroll: true });
  if (!isBusy) refresh();
}
function problem(error) {
  const message =
    messages[error.message] ||
    t("Request failed. Check the hub.", "请求失败，请检查电脑总控。");
  if (error.message === "unpaired") {
    if (globalThis.loomfleetDirect) {
      globalThis.loomfleetDirect.end("revoked");
      return;
    }
    const wasConnected = !!state || requested || !!pendingCode;
    requested = false;
    pairPage("", "", wasConnected ? message : "");
    status.hidden = true;
  } else if (error.message === "offline") {
    status.hidden = false;
    status.textContent = message;
    if (!state && !pendingCode && !globalThis.loomfleetDirect?.remembered)
      pairPage();
  } else notify(message);
}
function poll(delay) {
  clearTimeout(timer);
  if (!document.hidden && (state || pendingCode || !status.hidden))
    timer = setTimeout(refresh, delay);
}
async function refresh() {
  clearTimeout(timer);
  if (isBusy || document.hidden) return;
  const seq = ++generation;
  try {
    const info = await api("board", { offset, id: task });
    if (seq !== generation) return;
    status.hidden = true;
    if (!info.paired) {
      requested = !!info.code;
      pairPage(info.code, info.remaining);
    } else {
      const fresh = !state || state.ref !== info.ref;
      state = info;
      pendingCode = "";
      if (fresh) {
        view = "home";
        task = "";
        draft = null;
        historyReady = false;
        history.replaceState(
          { page: "home" },
          "",
          location.pathname + location.search,
        );
      }
      render();
    }
  } catch (e) {
    if (seq !== generation) return;
    if (e.message === "denied" && task) {
      changeView("home");
      return;
    }
    problem(e);
  } finally {
    if (seq === generation)
      poll(
        !status.hidden
          ? 4100
          : pendingCode
            ? 1400
            : state?.detail?.status === "working" ||
                state?.runs.some((r) => r.status === "working")
              ? 2200
              : 6200,
      );
  }
}
async function action(fn, control) {
  if (isBusy || control?.disabled) return;
  isBusy = true;
  clearTimeout(timer);
  generation++;
  $("#notice").hidden = true;
  if (control) {
    control.disabled = true;
    control.setAttribute("aria-busy", "true");
  }
  try {
    await fn();
  } catch (e) {
    problem(e);
  } finally {
    if (control?.isConnected) {
      control.disabled = false;
      control.removeAttribute("aria-busy");
    }
    isBusy = false;
    if (state || pendingCode) refresh();
    else poll(3700);
  }
}
const actions = {
  home: () => {
    offset = 0;
    changeView("home");
  },
  devices: () => changeView("devices"),
  create: (key) => create(key),
  target: (id) => create("", id),
  page: (k) => {
    offset = Math.max(0, offset + Number(k));
    window.scrollTo(0, 0);
  },
  detail: (id) => changeView("detail", id),
  back: () => {
    if (historyReady) history.back();
    else changeView("home");
  },
  sync: () => {
    if ($("#preview") && state?.detail) preview(state.detail);
  },
  language: () => {
    const code = zh ? "en" : "zh";
    localStorage.setItem("lang", code);
    location.replace("/?" + code);
  },
  resume: () => api("hold", { id: task, held: false }),
  pause: async () => {
    if (
      await confirmAction(
        t("Pause this task?", "暂停此任务？"),
        t(
          "Running steps continue. Future steps wait and queue deadlines still apply.",
          "正在执行的步骤会继续，后续步骤暂停派发。排队期限保持不变。",
        ),
        t("Pause task", "暂停任务"),
      )
    )
      await api("hold", { id: task, held: true });
  },
  cancel: async () => {
    if (
      await confirmAction(
        t("Cancel this task?", "取消此任务？"),
        t(
          "Workers will be asked to stop. Already dispatched model steps may still cost money.",
          "会通知设备停止任务。已发出的模型请求仍可能计费。",
        ),
        t("Cancel task", "确认取消"),
        true,
      )
    )
      await api("cancel", { id: task });
  },
  leave: async () => {
    if (
      state &&
      !(await confirmAction(
        state.trusted
          ? t("Forget this computer?", "解除信任并断开？")
          : t("Disconnect this phone?", "断开这部手机？"),
        state.trusted && globalThis.loomfleetDirect?.recovering
          ? t(
              "Offline. This removes the key from this phone only. Revoke the phone on the computer before pairing again. Submitted tasks continue.",
              "当前离线，只能删除手机上的密钥。重新配对前，请在电脑「手机控制」中撤销旧授权。已提交的任务继续运行。",
            )
          : t(
              "Submitted tasks continue. Reconnecting requires a new pairing on the computer.",
              "已提交的任务会继续。再次连接需要在电脑上重新配对。",
            ),
        t("Disconnect", "确认断开"),
        true,
      ))
    )
      return;
    if (state?.trusted && globalThis.loomfleetDirect?.remembered) {
      if (!window.Handset.forget()) throw new Error("offline");
      try {
        await api("leave");
      } finally {
        globalThis.loomfleetDirect.end("left");
      }
      return;
    }
    await api("leave");
    if (globalThis.loomfleetDirect) {
      globalThis.loomfleetDirect.end("left");
      return;
    }
    localStorage.removeItem(bindingName);
    binding = random(32);
    localStorage.setItem(bindingName, binding);
    requested = false;
    pairPage(
      "",
      "",
      t(
        "Disconnected. Pair again on your computer to reconnect.",
        "已断开，如需重新连接请在电脑上配对。",
      ),
    );
  },
};
document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-do]");
  if (!el || !Object.hasOwn(actions, el.dataset.do)) return;
  e.preventDefault();
  action(() => actions[el.dataset.do](el.dataset.key), el);
});
window.addEventListener("popstate", (e) => {
  if (!state) return;
  const page = e.state?.page;
  changeView(
    page === "devices"
      ? "devices"
      : page === "detail" && e.state.id
        ? "detail"
        : "home",
    e.state?.id || "",
    false,
  );
});
document.addEventListener("visibilitychange", () => {
  clearTimeout(timer);
  if (!document.hidden) refresh();
});
if (globalThis.loomfleetDirect)
  globalThis.loomfleetDirect.reloadBoard = refresh;
window.addEventListener("online", refresh);
window.addEventListener("pageshow", (e) => {
  if (e.persisted) refresh();
});
top();
refresh();
