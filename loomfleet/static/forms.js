import {
  $,
  all,
  activeNodes,
  api,
  agentFields,
  bindForm,
  boxIcon,
  button,
  bytes,
  confirmDialog,
  ctx,
  dialog,
  displayPolicy,
  field,
  fmt,
  goals,
  h,
  hint,
  icon,
  iconBtn,
  maybe,
  modes,
  nodeName,
  notify,
  on,
  option,
  recipe,
  recipeNames,
  submit,
  t,
  timestamp,
} from "./common.js";
import { detail } from "./reports.js";
import "./invitations.js";

const cancel = () => button(t("Cancel", "取消"), "close");
const tag = (label) => `<span class="tag">${h(label)}</span>`;
const check = (key, label, checked = false, attrs = "") =>
  `<label class="check"><input type="checkbox" value="${h(key)}" ${checked ? "checked" : ""} ${attrs}>${h(label)}</label>`;
const names = (key) => [
  ...new Set(activeNodes().flatMap(([, n]) => n[key] || [])),
];
const enabledEngines = () => names("engines").filter((k) => k !== "builtin");
const tools = () => [
  ...new Set([...Object.keys(recipeNames), ...names("recipes")]),
];
const nodeOptions = () =>
  activeNodes()
    .map(([id, n]) =>
      option(id, nodeName(id) + (n.online ? "" : " · " + t("Offline", "离线"))),
    )
    .join("");
const folderNote = () =>
  `<div class="path-label">${icon("folder", 17)}<span>${h(ctx.board.project)}</span></div>`;

async function selectFiles(
  before,
  done,
  { assets = false, match = null } = {},
) {
  const items = await api(assets ? "asset_catalog" : "catalog");
  const ceiling = ctx.board.limits.files;
  const selected = new Set(before.filter((name) => items.includes(name)));
  dialog(
    t("Choose files", "选择文件"),
    `${folderNote()}
 <div class="filters plain"><label class="search">${icon("search")}<input id="file-query" autofocus type="search" aria-label="${t("Filter files", "搜索文件")}" placeholder="${t("Search by filename or extension", "按文件名或后缀搜索")}"></label>${maybe(match, check("", t("Compatible only", "仅适用文件"), true, 'id="compatible"'))}</div>
 <div class="between"> <span id="count" aria-live="polite"></span><div class="actions"><button type="button" class="quiet" id="select-shown">${t("Select shown", "全选当前列表")}</button><button type="button" class="quiet" id="clear-files">${t("Clear", "清空")}</button></div></div>
 <div class="file-list" id="files"></div>
 ${maybe(ctx.board.limits.catalog && items.length === ctx.board.limits.catalog, hint(t("Catalog limit reached. Adjust it in Settings.", "达到列表上限，可到设置中调整。")))}
 <p class="subtext">${t("Hidden items, protected formats and .loomignore matches stay excluded.", "已排除隐藏项、受保护格式及 .loomignore 指定的路径。")}</p>`,
    cancel() +
      `<button id="use-files" class="btn primary">${t("Use selection", "使用所选文件")}</button>`,
    "overlay",
  );
  let visible = [];
  function update() {
    $("#count").textContent =
      t("Selected ", "已选 ") +
      fmt(selected.size) +
      " / " +
      fmt(visible.length) +
      t(" shown", " 个可见文件");
  }
  function render() {
    const query = $("#file-query").value.trim().toLowerCase();
    visible = items.filter(
      (f) =>
        (!$("#compatible")?.checked || match.test(f)) &&
        f.toLowerCase().includes(query),
    );
    $("#files").innerHTML =
      visible.map((f) => check(f, f, selected.has(f))).join("") ||
      `<p class="padded">${t("No matching files. Check the project folder and filters.", "没有匹配的文件，请检查项目目录和筛选条件。")}</p>`;
    update();
  }
  $("#files").onchange = (e) => {
    if (e.target.checked) selected.add(e.target.value);
    else selected.delete(e.target.value);
    update();
  };
  $("#file-query").oninput = render;
  if ($("#compatible")) $("#compatible").onchange = render;
  $("#clear-files").onclick = () => {
    selected.clear();
    render();
  };
  $("#select-shown").onclick = () => {
    if (
      !assets &&
      ceiling &&
      new Set([...visible, ...selected]).size > ceiling
    ) {
      notify(
        t(
          `Select up to ${ceiling} text files.`,
          `最多选择 ${ceiling} 个文本文件。`,
        ),
        true,
      );
      return;
    }
    visible.forEach((f) => selected.add(f));
    render();
  };
  $("#use-files").onclick = () => {
    if (!assets && ceiling && selected.size > ceiling) {
      notify(
        t(
          `Select up to ${ceiling} text files.`,
          `最多选择 ${ceiling} 个文本文件。`,
        ),
        true,
      );
      return;
    }
    $("#overlay").close();
    done(Array.from(selected));
  };
  render();
}
export async function create(key = "") {
  ctx.run = "";
  const preset = Object.hasOwn(recipeNames, key) ? key : "table-audit";
  const mode = key === "probe" ? "probe" : "recipe";
  const b = ctx.board;
  const engines = enabledEngines();
  const seconds = b.limits.queue_seconds;
  const queueLabel = !seconds
    ? t("No deadline", "不设排队时限")
    : seconds % 3600
      ? fmt(seconds) + t(" s", " 秒")
      : fmt(seconds / 3600) + t(" h", " 小时");
  const form = `<form id="task-form" class="form">
 ${folderNote()}
 ${field(t("Task type", "任务类型"), "mode", `<select id="mode">${["recipe", "team", "report", "single", "probe"].map((k) => option(k, modes[k], mode === k)).join("")}</select>`)}
 <div id="recipe-area">${field(
   t("Tool", "执行工具"),
   "preset",
   `<select id="preset">${tools()
     .map((k) => option(k, recipe(k), k === preset))
     .join("")}</select>`,
 )}</div>
 <div id="guidance"></div>
 ${field(t("Task name or instruction", "名称或任务要求"), "goal", `<textarea id="goal" rows="2" required maxlength="6000" placeholder="${t("Describe the outcome you want", "请说明目标和验收条件")}"></textarea>`)}
 <section class="inputs"><div class="between"><h3>${t("Input files", "输入文件")}</h3>${button(t("Add files", "选择文件"), "pick-inputs", "plus", "small")}</div>
 <div id="selected" class="selection"></div></section>
 <div id="lookup-area" aria-live="polite" hidden></div>
 <details class="advanced"><summary>${t("Routing and verification", "派单范围与验收")}</summary>
 <div class="form">
 <div id="agent-area">${field(t("Agent", "执行 Agent"), "engine", `<select id="engine">${option("auto", t("Automatic", "自动分配"))}${engines.map((e) => option(e, e)).join("")}</select>`)}
 <div id="verify-area">${field(
   t("Check before delivery", "交付前检查"),
   "verify",
   `<select id="verify">${option("", t("No extra check", "不额外检查"))}${tools()
     .filter((k) => k !== "lookup")
     .map((k) => option(k, recipe(k)))
     .join("")}</select>`,
 )}
 ${field(t("Required output files", "指定交付文件"), "expected-files", '<textarea id="expected-files" rows="2" maxlength="7200" placeholder="report.md"></textarea>')}
 <small>${t("One relative path per line. If set, the final delivery must contain exactly these files.", "每行一个相对路径。填写后，只接受这份清单上的全部文件。")}</small>
 </div>
 <div id="extract-area">
 ${check("", t("Require an exact excerpt with a source line", "只接受能定位到原文行号的回答"), false, 'id="extract"')}
 <small>${t("Checks the quotation. You still need to judge whether it answers your question.", "检查原文中是否有这段文字。含义是否正确仍需核对。")}</small></div>
 ${field(t("Required text", "必须包含的文字"), "required-text", '<textarea id="required-text" rows="2" maxlength="10100"></textarea>')}
 <small>${t("One phrase per line. Each must appear in the delivered text or report.", "每行一个短语。每个短语都必须在交付内容或报告中出现。")}</small>
 </div>
 ${field(t("First assignment", "首个接单设备"), "target", `<select id="target">${option("", t("Any available worker", "自动选择设备"))}${nodeOptions()}</select>`)}
 <fieldset><legend>${t("Restrict every step to these workers", "将所有步骤限制在以下设备")}</legend>
 <div id="worker-pool" class="choices">${activeNodes()
   .map(([id]) => check(id, nodeName(id)))
   .join("")}</div>
 <small>${t("Leave empty to use any eligible worker.", "留空即允许所有匹配设备。")}</small></fieldset>
 ${field(t("Maximum queue time per step", "每一步最长排队时间"), "timeout", `<select id="timeout">${option("", t("Hub default · ", "跟随总控 · ") + queueLabel, true)}${[1, 6, 24, 72, 168].map((n) => option(n, n + t(n === 1 ? " hour" : " hours", " 小时"))).join("")}${option(0, t("No deadline", "不设排队时限"))}</select>`)}
 <div id="clone-area">${check("", t("Send a filtered copy of this entire project", "发送经过过滤的整个项目副本"), false, 'id="clone"')}</div>
 </div></details>
 ${maybe(b.paused, hint(t("Dispatch is paused. This task will wait.", "派单已暂停，此任务将进入队列。"), "warn"))}
 </form>`;
  dialog(
    t("New task", "新建任务"),
    form,
    cancel() + submit(t("Run task", "提交任务"), "task-form", "run"),
  );
  let input = [];
  let lastDefault = "";
  let requestId = 0;
  async function setupLookup() {
    const current = ++requestId;
    const area = $("#lookup-area");
    if ($("#mode").value !== "recipe" || $("#preset").value !== "lookup") {
      area.hidden = true;
      area.innerHTML = "";
      return;
    }
    area.hidden = false;
    if (input.length !== 1) {
      area.innerHTML = hint(
        t(
          "Add one CSV or TSV to see its columns.",
          "选择一个 CSV 或 TSV 文件后，这里会显示可筛选的列。",
        ),
      );
      return;
    }
    area.innerHTML = hint(t("Reading columns…", "正在读取列名…"));
    try {
      const meta = await api("columns", { path: input[0] });
      if (!area.isConnected || requestId !== current) return;
      const columns = meta.columns.map((name) => option(name, name)).join("");
      area.innerHTML = `<fieldset><legend>${t("Match rows", "匹配条件")}</legend>
        <div class="pair-fields">
          ${field(t("Filter column", "筛选列"), "match-key", `<select id="match-key">${columns}</select>`)}
          ${field(t("Equals", "等于"), "match-value", `<input id="match-value" maxlength="500" placeholder="${t("Leave blank for empty cells", "留空查缺值")}">`)}
        </div>
        ${field(t("Return column", "返回列"), "match-result", `<select id="match-result">${columns}</select>`)}
        ${check("", t("Sum returned values as decimals", "对返回的数值求和"), false, 'id="sum-values"')}
        <small>${t("Exact, case-sensitive match after trimming spaces. Leave the value blank to find missing cells.", "忽略首尾空格，区分大小写。等于一栏留空可查缺值。")}</small></fieldset>`;
    } catch (error) {
      if (area.isConnected && requestId === current)
        area.innerHTML = hint(error.message, "warn");
    }
  }
  function selection() {
    setupLookup();
    const full = $("#clone").checked && $("#mode").value === "recipe";
    $("#selected").innerHTML = full
      ? hint(
          t(
            "The worker receives all permitted files, regardless of this selection.",
            "执行设备会收到项目内全部允许文件，忽略当前勾选。",
          ),
          "warn",
        )
      : input.length
        ? input
            .slice(0, 6)
            .map(
              (f, i) =>
                `<span>${h(f)}${iconBtn(t("Remove ", "移除 ") + f, "remove-file", "x", String(i))}</span>`,
            )
            .join("") +
          maybe(input.length > 6, `<small>+${input.length - 6}</small>`)
        : `<small>${t("No files selected", "尚未选择文件")}</small>`;
    $("#task-form [data-do=pick-inputs]").disabled = full;
  }
  function update(reset) {
    const mode = $("#mode").value;
    const tool = $("#preset").value;
    const isTool = mode === "recipe";
    const isAI = !isTool && mode !== "probe";
    $("#recipe-area").hidden = !isTool;
    $("#clone-area").hidden = !isTool || tool === "lookup";
    $("#agent-area").hidden = !isAI;
    $("#verify-area").hidden = !(mode === "team" || mode === "single");
    $("#extract-area").hidden = mode !== "report";
    const next = isTool ? recipe(tool) : mode === "probe" ? modes.probe : "";
    if (!$("#goal").value || $("#goal").value === lastDefault)
      $("#goal").value = next;
    lastDefault = next;
    const guidance = isTool
      ? recipeNames[tool]?.[1] ||
        t(
          "Uses the command configured by the worker owner.",
          "使用执行设备机主配置的固定命令。",
        )
      : mode === "probe"
        ? t(
            "Every selected online worker will compare the same text snapshot. No model is used.",
            "所选在线设备会核对同一份文本快照，不调用模型。",
          )
        : !engines.length
          ? t(
              "No agent is enabled yet. Enable one in Settings or on a worker. Your task can still be queued.",
              "暂无可用 Agent。请在设置或执行设备上启用。你仍可提交并等待。",
            )
          : t(
              "Selected text and project notes may be sent to enabled model providers. Model usage may cost money.",
              "所选文本和项目备注可能发送给已启用的模型服务，并产生费用。",
            );
    $("#guidance").innerHTML = hint(guidance, isAI ? "warn" : "info");
    if (reset) {
      input = [];
      $("#clone").checked = false;
    }
    selection();
  }
  on("pick-inputs", () =>
    selectFiles(
      input,
      (files) => {
        input = files;
        selection();
      },
      {
        assets: $("#mode").value === "recipe",
        match:
          $("#mode").value === "recipe"
            ? recipeNames[$("#preset").value]?.[3]
            : null,
      },
    ),
  );
  on("remove-file", (i) => {
    input.splice(Number(i), 1);
    selection();
  });
  $("#mode").onchange = () => update(true);
  $("#preset").onchange = () => update(true);
  $("#clone").onchange = selection;
  update(false);
  bindForm("#task-form", async () => {
    const mode = $("#mode").value;
    const tool = $("#preset").value;
    const full = mode === "recipe" && $("#clone").checked;
    const target = $("#target").value;
    const workers = all("#worker-pool input:checked").map((c) => c.value);
    const goal = $("#goal").value.trim();
    if (!goal) throw new Error(t("Describe the task.", "请填写任务要求。"));
    if (target && workers.length && !workers.includes(target))
      throw new Error(
        t(
          "Include the first worker in your group.",
          "首个接单设备必须包含在所选范围内。",
        ),
      );
    if (
      !full &&
      mode === "recipe" &&
      Object.hasOwn(recipeNames, tool) &&
      !input.length
    )
      throw new Error(
        t("Add at least one input file.", "请先选择至少一个输入文件。"),
      );
    if (
      full &&
      !(await confirmDialog(
        t("Send a project copy?", "发送项目副本？"),
        t(
          "Check .loomignore and exclude private files before continuing. The selected worker can keep permitted data.",
          "请先检查 .loomignore 并排除私人文件。执行设备可能保留全部允许的数据。",
        ),
        t("Send copy", "发送副本"),
        true,
      ))
    )
      return;
    const payload = {
      goal,
      mode,
      files: input,
      target,
      workers,
    };
    // Omit this field unless the operator overrides the hub policy for this task.
    if ($("#timeout").value !== "")
      payload.queue_timeout = Number($("#timeout").value) * 3600;
    if (mode === "recipe") {
      payload.recipe = tool;
      payload.clone = full;
      if (tool === "lookup") {
        if (input.length !== 1 || !$("#match-key"))
          throw new Error(
            t(
              "Choose one CSV or TSV with distinct headers.",
              "请选择一个列名完整且不重复的 CSV 或 TSV 文件。",
            ),
          );
        payload.lookup = [
          $("#match-key").value,
          $("#match-value").value,
          $("#match-result").value,
        ];
        payload.sum_values = $("#sum-values").checked;
      }
    }
    if (!["recipe", "probe"].includes(mode)) {
      payload.engine = $("#engine").value;
      const lines = (id) =>
        $(id)
          .value.split(/\r?\n/)
          .map((s) => s.trim())
          .filter(Boolean);
      payload.required_text = lines("#required-text");
      if (mode !== "report") payload.expected_files = lines("#expected-files");
      if (mode === "report" && $("#extract").checked) {
        if (!input.length)
          throw new Error(
            t(
              "Add a source file for exact extraction.",
              "原文提取至少需要一个输入文件。",
            ),
          );
        payload.extract = true;
      }
    }
    if (["team", "single"].includes(mode) && $("#verify").value)
      payload.verify = $("#verify").value;
    const out = await api("start", payload);
    await detail(out.id);
    await ctx.refresh();
  });
}

const workerStates = {
  available: t("Available", "空闲"),
  busy: t("Busy", "忙碌"),
  offline: t("Offline", "离线"),
  paused: t("Paused", "已暂停"),
};
function workerState(n) {
  if (n.paused) return "paused";
  if (!n.online) return "offline";
  return n.busy ? "busy" : "available";
}
const osName = (n) => (n.os === "Darwin" ? "macOS" : n.os);
function workerCard([id, n]) {
  const engines = (n.engines || []).filter((k) => k !== "builtin");
  const status = workerStates[workerState(n)];
  return `<section class="card worker-card"><div class="between"><span class="live ${n.online && !n.paused ? "" : "off"}"><i></i>${status}</span>${maybe(id === ctx.board.local, tag(t("Hub", "总控")))}${maybe(n.invitation, `<code class="worker-code" title="${t("Invitation reference", "邀请编号")}">${h(n.invitation)}</code>`)}</div>
 <div class="line">${boxIcon("devices", n.online ? "indigo" : "muted")}<div class="row-copy"><h2 title="${h(nodeName(id))}">${h(n.name)}</h2><small>${h([osName(n), n.arch, n.cpu ? n.cpu + t(" cores", " 核") : ""].filter(Boolean).join(" · ") || "—")}</small></div></div>
 <div class="tags">${engines.map(tag).join("") || tag(t("Local tools only", "仅本地工具"))}${tag((n.recipes?.length || 0) + t(" tools", " 个工具"))}${maybe(displayPolicy(n), tag(displayPolicy(n)))}</div>
 <div class="between"><small>${h(timestamp(n.last, true))}</small>${button(t("Manage", "管理"), "worker", "settings", "small", id, `aria-label="${h(t("Manage ", "管理 ") + nodeName(id))}"`)}</div>
 </section>`;
}
export function devices(title) {
  const prompt = t(
    "Name, tool or invitation reference",
    "名称、工具或邀请编号",
  );
  return `${title(t("Workers", "设备"), t("Each trusted computer pulls its own assignments.", "每台已配对的电脑会主动领取适合自己的任务。"), button(t("Invite worker", "邀请设备"), "invite", "plus", "primary"))}
  <section class="card">
  <div class="padded between wrap">
    <div><h2 id="online-count"></h2><p id="pairing-summary"></p></div>
    <div class="actions wrap">${button(t("Check connections", "检查连接"), "create", "pulse", "", "probe")}${button(t("Manage invitations", "管理邀请"), "pending-invites", "layers")}</div>
  </div>
  <div class="filters worker-filters">
    <label class="search">${icon("search")}<input id="worker-query" type="search" aria-label="${prompt}" placeholder="${prompt}" maxlength="120" autocomplete="off" spellcheck="false"></label>
    <select id="worker-status" aria-label="${t("Worker status", "设备状态")}">${option("", t("All statuses", "全部状态"))}${Object.entries(
      workerStates,
    )
      .map(([key, label]) => option(key, label))
      .join("")}</select>
    <small id="worker-matches" role="status"></small>
  </div>
  </section>
  <div id="worker-results"></div>
  <section class="card padded between wrap"><div><h2>${t("Remote workspaces", "远程工作空间")}</h2><p>${t("Grant an MCP client access to specific files for a limited time.", "让 MCP 客户端在限定时间内读写指定文件，修改需经你确认。")}</p></div>
  <div class="actions wrap">${button(t("View access", "查看授权"), "grants", "lock")}${button(t("New grant", "新建授权"), "grant", "plus")}</div></section>`;
}
export function refreshDevices(replace) {
  const b = ctx.board,
    nodes = activeNodes().sort(
      ([a, x], [c, y]) =>
        Number(c === b.local) - Number(a === b.local) ||
        (x.invitation || "").localeCompare(y.invitation || ""),
    );
  const online = nodes.filter(([, n]) => n.online).length;
  const query = $("#worker-query"),
    status = $("#worker-status");
  const q = query.value.trim().normalize("NFC").toLowerCase();
  const rows = nodes.filter(([id, n]) => {
    if (status.value && workerState(n) !== status.value) return false;
    if (!q) return true;
    const tools = n.recipes || [];
    return [
      id,
      n.name,
      osName(n),
      n.arch,
      n.version,
      n.invitation ? `loomfleet-${n.invitation}.invite.json` : "",
      ...(n.engines || []),
      ...(n.skills || []),
      ...tools,
      ...tools.map(recipe),
    ].some((value) => value?.normalize("NFC").toLowerCase().includes(q));
  });
  $("#online-count").textContent =
    `${fmt(online)} / ${fmt(nodes.length)}` + t(" online", " 台在线");
  $("#pairing-summary").textContent =
    fmt(b.invitation_count) +
    t(" unused invitations", " 份未用邀请") +
    ` · TLS ${b.port} · ` +
    (b.endpoint || t("Automatic address", "自动选择地址"));
  $("#main [data-do=pending-invites]").disabled = !b.invitation_count;
  const count = fmt(rows.length) + t(" shown", " 台匹配");
  if ($("#worker-matches").textContent !== count)
    $("#worker-matches").textContent = count;
  const results = $("#worker-results");
  replace(
    results,
    rows.length
      ? `<div class="worker-grid">${rows.map(workerCard).join("")}</div>`
      : `<div class="card empty"><h2>${t("No matching workers", "没有匹配的设备")}</h2>${button(t("Clear filters", "清除筛选"), "reset-workers", "x", "small")}</div>`,
  );
}
on("reset-workers", () => {
  $("#worker-status").value = "";
  const query = $("#worker-query");
  query.value = "";
  query.dispatchEvent(new Event("input"));
  query.focus();
});

on("worker", (id) => {
  const n = ctx.board.nodes[id];
  const local = id === ctx.board.local;
  const pairs = [
    [t("Worker ID", "设备编号"), id],
    ...(n.invitation
      ? [[t("Invitation reference", "邀请编号"), n.invitation]]
      : []),
    [
      t("System", "操作系统"),
      [n.os === "Darwin" ? "macOS" : n.os, n.arch].filter(Boolean).join(" · "),
    ],
    [t("Version", "版本"), n.version],
    ...(n.os === "Darwin" && n.online
      ? [
          [
            t("Mac display", "Mac 屏幕"),
            displayPolicy(n) || t("Not reported", "未上报"),
          ],
        ]
      : []),
    [t("Last contact", "最近连接"), timestamp(n.last)],
    [
      t("Agents", "Agent"),
      (n.engines || []).filter((k) => k !== "builtin").join(", "),
    ],
    [t("Skills", "技能"), (n.skills || []).join(", ")],
  ];
  const body = `<dl class="properties">${pairs.map(([k, v]) => `<div><dt>${k}</dt><dd>${h(v || "—")}</dd></div>`).join("")}</dl>
 <h3>${t("Available tools", "可用工具")}</h3><div class="tags">${(n.recipes || []).map((r) => tag(recipe(r))).join("")}</div>
 ${!local ? hint(t("This worker controls its own model permissions.", "模型使用权限由执行设备的机主决定。")) : ""}`;
  dialog(
    nodeName(id),
    body,
    (local
      ? button(
          t("Agent settings", "Agent 设置"),
          "nav",
          "settings",
          "",
          "settings",
        )
      : button(t("Revoke", "撤销设备"), "revoke", "x", "text-danger", id)) +
      button(
        n.paused ? t("Resume", "恢复接单") : t("Pause", "暂停接单"),
        "disable",
        n.paused ? "run" : "pause",
        "",
        id,
      ) +
      button(t("Grant access", "工作区授权"), "grant", "lock", "primary", id),
  );
});
on("revoke", async (id) => {
  if (
    !(await confirmDialog(
      t("Revoke this worker?", "撤销设备授权？"),
      t(
        "This identity will stop receiving tasks. Rejoining requires a fresh invitation and a new identity.",
        "设备将停止接单，相关授权同时失效。重新加入需要新邀请和新身份。",
      ),
      t("Revoke access", "撤销授权"),
      true,
    ))
  )
    return;
  await api("revoke", { id });
  $("#sheet").close();
  await ctx.refresh();
});
on("disable", async (id) => {
  await api("disable", { id });
  $("#sheet").close();
  await ctx.refresh();
});
on("grants", async () => {
  const grants = await api("grants");
  const rows = grants
    .map(
      (
        g,
      ) => `<div class="grant"><div><b>${h(nodeName(g.node))}</b> · <code>${h(g.id)}</code>
 <p>${g.files} ${t("read", "可读")} · ${g.write} ${t("propose edits", "可提议修改")} · ${g.resources} ${t("results", "份结果")}</p>
 <small>${g.expires === null ? t("Until revoked", "长期有效，直至撤销") : t("Expires ", "失效时间 ") + timestamp(g.expires)}</small></div>${button(t("Revoke", "撤销"), "drop", "x", "small text-danger", g.id)}</div>`,
    )
    .join("");
  dialog(
    t("Active grants", "有效授权"),
    rows || hint(t("There are no active grants.", "暂无有效授权。")),
    button(t("New grant", "新建授权"), "grant", "plus", "primary"),
  );
});
on("drop", async (grant) => {
  if (
    !(await confirmDialog(
      t("Revoke this grant?", "撤销此授权？"),
      t(
        "This client will lose access to the selected files.",
        "客户端将不能继续访问已选文件。",
      ),
      t("Revoke", "撤销"),
      true,
    ))
  )
    return;
  await api("drop", { grant });
  $("#sheet").close();
  notify(t("Grant revoked.", "授权已撤销。"));
});
on("grant", (id) => {
  let files = [];
  const latest = ctx.board.recent.filter(
    (r) =>
      !r.other_project && !r.sample && ["ready", "done"].includes(r.status),
  );
  const maximum = ctx.board.limits.grant_hours;
  const body = `<form class="form" id="grant-form">
 ${field(t("Worker", "授权设备"), "grantee", `<select id="grantee" required>${nodeOptions()}</select>`)}
 ${field(
   t("Expires in", "有效期"),
   "duration",
   `<select id="duration">${[15, 60, 240, 1440, 10080, 43200]
     .filter((n) => !maximum || n <= maximum * 60)
     .map((n) =>
       option(
         n,
         n >= 1440
           ? n / 1440 + t(" day(s)", " 天")
           : n + t(" minutes", " 分钟"),
         n === 60,
       ),
     )
     .join(
       "",
     )}${option("custom", t("Custom minutes", "自定义分钟数"))}${maximum ? "" : option("permanent", t("Until revoked", "永久，直至撤销"))}</select>`,
   maximum
     ? t(
         `Up to ${maximum} h. Change this in Settings → Permissions & limits.`,
         `最长 ${maximum} 小时，可在「设置 → 权限与限制」调整。`,
       )
     : "",
 )}
 <div id="custom-grant" hidden>${field(t("Minutes", "分钟"), "grant-minutes", `<input type="number" id="grant-minutes" min="1" max="${(maximum || 50000000) * 60}" required disabled value="60">`)}</div>
 <div class="between"><h3>${t("Text files", "文本文件")}</h3>${button(t("Choose files", "选择文件"), "grant-pick", "plus", "small")}</div>
 <div id="grant-files"></div>${check("", t("Allow proposed edits to selected files", "允许对所选文件提出修改建议"), false, 'id="grant-write"')}
 ${maybe(latest.length, `<fieldset><legend>${t("Share recent results and diffs", "共享近期结果与差异")}</legend><div class="choices" id="grant-results">${latest.map((r) => check(r.id, goals(r))).join("")}</div></fieldset>`)}
 ${hint(t("Proposed changes require owner review. Shared results can include file contents.", "修改提案需要总控确认。共享的结果和差异可能包含文件原文。"), "warn")}</form>`;
  dialog(
    t("New MCP grant", "新建 MCP 授权"),
    body,
    cancel() + submit(t("Create grant", "生成授权"), "grant-form", "lock"),
  );
  if (id) $("#grantee").value = id;
  $("#duration").onchange = () => {
    $("#custom-grant").hidden = $("#grant-minutes").disabled =
      $("#duration").value !== "custom";
  };
  on("grant-pick", () =>
    selectFiles(files, (selected) => {
      files = selected;
      $("#grant-files").innerHTML =
        `<div class="tags">${files.map(tag).join("")}</div>`;
    }),
  );
  bindForm("#grant-form", async () => {
    const resources = all("#grant-results input:checked").map((el) => el.value);
    if (!(files.length || resources.length))
      throw new Error(t("Choose files or results.", "请选择文件或结果。"));
    const duration = $("#duration").value;
    const permanent = duration === "permanent";
    const ttl =
      Number(duration === "custom" ? $("#grant-minutes").value : duration) * 60;
    const node = $("#grantee").value;
    if (
      permanent &&
      !(await confirmDialog(
        t("Grant access until revoked?", "确认永久授权？"),
        nodeName(node) +
          " · " +
          t(
            "Access includes future changes to the selected files and survives hub restarts. Revoke it under Active grants.",
            "将持续允许读取所选文件的后续变更，重启总控后仍有效。可在「有效授权」撤销。",
          ),
        t("Grant access", "确认授权"),
      ))
    )
      return;
    const result = await api("grant", {
      node,
      files,
      write: $("#grant-write").checked ? files : [],
      resources,
      ...(permanent ? { permanent: true } : { ttl }),
    });
    dialog(
      t("Access granted", "授权已创建"),
      `<p>${t("Use this command in the approved worker’s MCP client.", "在所选工作端的 MCP 客户端中配置以下命令。")}</p><pre class="raw">loomfleet mcp --grant ${h(result.grant)}</pre>`,
      button(t("Done", "完成"), "close", "check", "primary"),
      "sheet",
      "narrow",
    );
  });
});

export async function preferences(title) {
  const [prefs, agents] = await Promise.all([
    api("preferences"),
    api("agents"),
  ]);
  const b = ctx.board;
  const markup = `${title(t("Settings", "设置"), t("Control your project, routing and local permissions.", "管理项目、派单规则和本机权限。"), button(b.paused ? t("Resume queue", "恢复派单") : t("Pause queue", "暂停派单"), "pause", b.paused ? "run" : "pause"))}
 <div class="split settings-grid"><div class="stack">
 <form id="settings-form" class="card padded form">
 <h2>${t("Workspace", "项目工作区")}</h2>
 ${field(t("Project folder", "项目目录"), "project", `<div class="input-combo"><input id="project" required value="${h(prefs.project)}">${button(t("Browse", "浏览"), "browse", "folder", "small")}</div>`, t("Switching projects revokes all existing workspace grants.", "切换项目将撤销当前所有工作区授权。"))}
 ${field(t("Shared project notes", "共享项目备注"), "memory", `<textarea id="memory" rows="3" maxlength="5000" placeholder="${t("Writing rules, terminology or acceptance criteria", "写作规范、专有名词或验收条件")}">${h(prefs.memory)}</textarea>`, t("Included with new model tasks. Keep private data out.", "内容会随新模型任务发出，请不要填写敏感信息。"))}
 ${field(t("Worker address", "设备连接地址"), "endpoint", `<input id="endpoint" placeholder="${t("Auto-detect LAN", "自动选择局域网地址")}" value="${h(prefs.endpoint)}">`, t("IP or DNS name only. Applies to new invitations.", "只填写 IP 或域名，对新邀请生效。"))}

 ${check("", t("Apply approved model changes automatically", "模型复核通过后自动写入项目"), prefs.auto, 'id="auto"')}
 <p class="subtext">${t("Keep this off for manual review. MCP proposals always require owner approval.", "默认关闭，保留人工验收。MCP 提案始终需要总控确认。")}</p>
 <div class="actions">${submit(t("Save workspace", "保存工作区"), "settings-form")}</div></form>
 <form id="agent-form" class="card padded form">
 <h2>${t("Agents on this computer", "本机 Agent")}</h2>
 ${field(t("Display name", "显示名称"), "agent-name", `<input id="agent-name" maxlength="80" value="${h(agents.name || b.nodes[b.local].name)}">`)}
 ${agentFields(agents)}
 <div class="actions">${submit(t("Save permissions", "保存权限"), "agent-form")}</div></form>
 </div>
 <div class="stack">
 ${budgetCard(b.budget)}
 <section class="card padded form"><h2>${t("Permissions & limits", "权限与限制")}</h2><p>${t("Choose grant lifetimes, file sizes, device limits and queue behavior.", "设置授权时长、文件大小、设备数量、并发和排队规则。")}</p>
 ${button(t("Adjust limits", "调整限制"), "edit-limits", "lock")}</section>
 <section class="card padded form"><h2>${t("System checks", "系统检查")}</h2>
 <p>${t("Inspect the local database, disk and worker certificate. No data is uploaded.", "检查本地数据库、磁盘和设备证书。不会上传数据。")}</p>
 ${button(t("Run diagnostics", "运行诊断"), "doctor", "pulse")}
 ${button(t("Review storage", "查看存储占用"), "storage", "box")}
 ${button(t("Try sample check", "运行示例质检"), "sample", "table")}</section>
 <section class="card padded form"><h2>${t("Private access", "访问控制")}</h2><p>${t("Lock this tab and reopen it from the hub when needed. Workers continue running.", "锁定此标签页后，可从总控重新打开。已连接设备会继续工作。")}</p>${button(t("Lock console", "锁定控制台"), "signout", "lock")}</section>
 <section class="card padded form"><h2>${t("Recent activity", "近期动态")}</h2>
 <div class="events">${
   b.events
     .slice(0, 9)
     .map(
       (e) =>
         `<div><time>${timestamp(e.t, true)}</time><span>${h(e.text)}</span></div>`,
     )
     .join("") || "—"
 }</div></section>
 </div></div>`;
  function bind() {
    bindForm("#settings-form", async () => {
      const project = $("#project").value.trim();
      const auto = $("#auto").checked;
      if (
        project !== prefs.project &&
        !(await confirmDialog(
          t("Switch project?", "切换项目？"),
          t(
            "This revokes current workspace grants. Existing tasks keep their original input snapshots.",
            "此操作将撤销已有工作区授权，已提交任务仍使用原来的输入快照。",
          ),
          t("Switch", "切换"),
          true,
        ))
      )
        return;
      if (
        auto &&
        (!prefs.auto || project !== prefs.project) &&
        !(await confirmDialog(
          t("Allow automatic writes?", "允许自动写入项目？"),
          t(
            "After model review and optional checks, new tasks can modify files in this project without another prompt.",
            "新任务在模型复核及可选检查通过后，将直接修改项目文件，不再提示确认。",
          ),
          t("Allow writes", "允许写入"),
          true,
        ))
      )
        return;
      await api("settings", {
        project,
        auto,
        memory: $("#memory").value,
        endpoint: $("#endpoint").value.trim(),
      });
      await ctx.refresh(true);
      notify(t("Workspace saved.", "工作区已保存。"));
    });
    bindForm("#agent-form", async () => {
      const allow = all('#agent-form input[name="allow"]:checked').map(
        (el) => el.value,
      );
      if (
        allow.some((k) => !agents.allowed.includes(k)) &&
        !(await confirmDialog(
          t("Enable model access?", "开启模型调用权限？"),
          t(
            "Tasks can send data to these adapters and use your account.",
            "任务将可以调用所选适配器、发送数据并使用你的账号。",
          ),
          t("Enable", "开启"),
        ))
      )
        return;
      await api("set_agents", {
        name: $("#agent-name").value.trim(),
        allow,
        model: $("#ollama")?.value.trim() || undefined,
        agent_seconds: $("#agent-seconds").valueAsNumber,
        max_input_mib: $("#file-tool-input").valueAsNumber,
      });
      await ctx.refresh(true);
      notify(
        t(
          "Permissions saved. Workers refresh automatically.",
          "已保存权限，设备会自动更新。",
        ),
      );
    });
  }
  return { markup, bind };
}
on("browse", async () => {
  const out = await api("browse");
  if (out.path && $("#project")) $("#project").value = out.path;
});
on("storage", async () => {
  const info = await api("storage");
  const pairs = [
    [t("Database", "数据库"), info.db_bytes],
    [t("Task folders", "任务目录"), info.run_bytes],
    [t("File blocks", "文件块"), info.block_bytes],
    [t("Reclaimable", "可释放"), info.unused_bytes],
    [t("Free space", "磁盘可用"), info.free_bytes],
  ];
  const body = `<dl class="properties">${pairs.map(([label, n]) => `<div><dt>${label}</dt><dd>${bytes(n)}</dd></div>`).join("")}</dl>
 ${hint(info.active ? t("Wait until running tasks finish before cleaning the cache.", "请等执行中的任务结束后再清理。") : t("Only unreferenced blocks over seven days old are eligible. Project files and saved results are kept.", "只清理超过七天且没有引用的文件块。保留项目原文与已保存结果。"))}`;
  dialog(
    t("Storage usage", "存储占用"),
    body,
    button(t("Close", "关闭"), "close") +
      button(
        t("Clean unused blocks", "清理闲置文件块"),
        "cleanup",
        "",
        "primary",
        "",
        info.active || !info.unused_count ? "disabled" : "",
      ),
    "sheet",
    "narrow",
  );
});
on("cleanup", async () => {
  if (
    !(await confirmDialog(
      t("Clear old unreferenced blocks?", "清理旧的闲置文件块？"),
      t("This operation cannot be undone.", "清理操作无法撤销。"),
      t("Clear", "清理"),
      true,
    ))
  )
    return;
  const info = await api("cleanup", { confirm: true });
  $("#sheet").close();
  notify(t("Reclaimed ", "已释放 ") + bytes(info.reclaimed_bytes));
});

export function budgetCard(stats) {
  const unlimited = stats.mode === "unlimited",
    paused = stats.mode === "paused";
  const title = t("Model steps today", "今日模型步骤");
  const localFree = stats.mode === "except_local";
  const number = localFree ? stats.counted : stats.total;
  const usage = localFree ? t("Counted ", "已计入 ") : t("Used ", "已用 ");
  const limit = unlimited
    ? t("Unlimited", "不限次数")
    : paused
      ? t("Paused", "已暂停")
      : t("Limit ", "上限 ") + fmt(stats.limit);
  const details = localFree
    ? t(
        `Local Ollama is unlimited. ${fmt(stats.local_ollama)} of ${fmt(stats.total)} steps were local.`,
        `本地 Ollama 不限次数。全队共 ${fmt(stats.total)} 步，其中本地 ${fmt(stats.local_ollama)} 步。`,
      )
    : paused
      ? t("File tools can still run.", "本地文件工具仍可运行。")
      : unlimited
        ? t(
            "No daily cap here. Providers may still limit usage.",
            "总控不设日限额，服务商仍可能限流。",
          )
        : t(
            "Includes planning, reviews and retries.",
            "含规划、复核与重试，文件工具不计入。",
          );
  return `<section class="card budget">
  <div class="card-head"><h2>${title}</h2>${button(t("Limits", "调整上限"), "budget", "settings", "ghost small")}</div>
  <strong>${usage}${fmt(number)} <small>· ${limit}</small></strong>
  ${!unlimited && !paused ? `<progress aria-label="${title}" max="${stats.limit}" value="${Math.min(number, stats.limit)}"></progress>` : ""}
  <p>${details}</p></section>`;
}

on("budget", async () => {
  const stats = await api("budget");
  const options = [
    [
      "except_local",
      t(
        "Unlimited local Ollama, cap other models",
        "本地 Ollama 不限，其余模型限额",
      ),
    ],
    ["shared", t("One shared limit for all models", "所有模型共享上限")],
    ["unlimited", t("Unlimited for all models", "所有模型不限次数")],
    ["paused", t("Pause new model tasks", "暂停所有模型派发")],
  ];
  const engines = Object.entries(stats.by_engine);
  const sheet = dialog(
    t("Daily model limits", "每日模型调用上限"),
    `<form id="budget-form" class="stack">
    <div><h3>${t("Dispatched today", "今日全队已派发")} · ${fmt(stats.total)}</h3>
    ${maybe(engines.length, `<p>${engines.map(([name, count]) => h(name) + " " + fmt(count)).join(" · ")}</p>`)}
    <p>${t("Planning, work, reviews and retries count separately. The hub resets these counts at local midnight. Provider billing can differ.", "规划、执行、复核和重试分别计数，总控当地零点重置。服务商的实际请求数和计费可能不同。")}</p></div>
    ${field(t("Limit policy", "计数方式"), "policy", `<select id="policy">${options.map(([k, label]) => option(k, label, k === stats.mode)).join("")}</select>`)}
    <div id="amount">${field(t("Steps per day", "每天最多派发次数"), "cap", `<input id="cap" type="number" min="1" step="1" required value="${stats.limit || 60}">`)}</div>
    <div id="policy-hint" aria-live="polite"></div>
    </form>`,
    cancel() + submit(t("Save limits", "保存上限"), "budget-form"),
    "sheet",
    "narrow",
  );
  function change() {
    const policy = $("#policy").value;
    const enabled = ["shared", "except_local"].includes(policy);
    $("#cap").disabled = !enabled;
    $("#amount").hidden = !enabled;
    $("#policy-hint").innerHTML =
      policy === "unlimited"
        ? hint(
            t(
              "All enabled agents can continue dispatching without a daily cap. Provider fees and rate limits still apply.",
              "所有已启用的 Agent 可持续接单。服务商的额度、限速和费用仍然适用。",
            ),
            "warn",
          )
        : policy === "paused"
          ? hint(
              t(
                "Running work can finish. File tools stay available.",
                "已派发任务可继续执行，文件工具不受影响。",
              ),
            )
          : policy === "except_local"
            ? hint(
                t(
                  "Local Ollama on compatible workers is unlimited. Every other model shares this daily allowance.",
                  "支持此功能的执行端可不限次调用本机 Ollama。其他模型共享上述额度。",
                ),
              )
            : hint(
                t(
                  "The entire fleet shares this limit. File tools are exempt.",
                  "所有电脑共享这个上限，文件工具不计入。",
                ),
              );
  }
  $("#policy").onchange = change;
  change();
  bindForm("#budget-form", async () => {
    const mode = $("#policy").value;
    const cap =
      mode === "unlimited"
        ? null
        : mode === "paused"
          ? 0
          : Number($("#cap").value);
    if (
      ["shared", "except_local"].includes(mode) &&
      (!Number.isSafeInteger(cap) || cap <= 0)
    )
      throw new Error(t("Enter a positive whole number.", "请输入正整数。"));
    if (
      mode === "unlimited" &&
      stats.mode !== "unlimited" &&
      !(await confirmDialog(
        t("Remove the daily limit?", "移除所有模型的每日上限？"),
        t(
          "The hub may resume queued tasks immediately and connected providers may charge your account.",
          "总控可能立即恢复排队任务。已连接的模型服务商可能会向你的账号收费。",
        ),
        t("Allow unlimited", "允许不限次调用"),
      ))
    )
      return;
    await api("budget", {
      cap,
      unlimited_ollama: mode === "except_local",
      previous: [stats.mode, stats.limit],
    });
    sheet.close();
    await ctx.refresh();
    notify(t("Model limits saved.", "已保存模型调用上限。"));
  });
});

on("edit-limits", async () => {
  const [previous, defaults] = await Promise.all([
    api("limits"),
    api("limits", { defaults: true }),
  ]);
  const groups = [
    [
      t("Access", "授权"),
      {
        grant_hours: t(
          "Maximum MCP grant duration (hours)",
          "MCP 授权最长时长（小时）",
        ),
        phone_hours: t(
          "Maximum phone session (hours)",
          "手机授权最长时长（小时）",
        ),
        invite_hours: t(
          "Single-use worker invitation (hours, minimum 1)",
          "一次性设备邀请有效期（小时，至少 1）",
        ),
      },
    ],
    [
      t("Files and search", "文件与搜索"),
      {
        files: t("Files per grant or text task", "每份授权或文本任务的文件数"),
        file_bytes: t("Bytes per text file", "单个文本文件字节数"),
        total_bytes: t("Total text input bytes", "文本输入总字节数"),
        proposal_files: t("Files per edit proposal", "每份修改提案文件数"),
        proposal_bytes: t(
          "Serialized proposal bytes (request ceiling 4 MiB)",
          "提案序列化字节数（请求上限 4 MiB）",
        ),
        catalog: t("Entries in the file picker", "文件选择器显示数量"),
        search_hits: t("Matches per MCP search", "MCP 搜索结果条数"),
        search_chars: t("Characters per matching line", "搜索结果每行字符数"),
      },
    ],
    [
      t("Devices and queue", "设备和队列"),
      {
        workers: t(
          "Enrolled workers including the hub",
          "已接入的执行设备数（含总控）",
        ),
        phones: t("Concurrent HTTPS phones", "同时在线的 HTTPS 手机数"),
        parallel: t("Concurrent steps across workers", "全队同时执行的步骤数"),
        queue_seconds: t(
          "Default wait per queued step (seconds)",
          "每步默认排队时长（秒）",
        ),
      },
    ],
  ];
  const names = Object.assign({}, ...groups.map(([, fields]) => fields));
  const body = groups
    .map(
      ([title, fields]) =>
        '<fieldset class="form"><legend>' +
        h(title) +
        "</legend>" +
        Object.entries(fields)
          .map(([key, label]) => {
            const min = key === "invite_hours" ? 1 : 0;
            const max = key.endsWith("_hours") ? 50000000 : 2147483647;
            const id = "limit-" + key;
            const input =
              '<input type="number" step="1" required id="' +
              id +
              '" min="' +
              min +
              '" max="' +
              max +
              '" value="' +
              previous[key] +
              '">';
            const note =
              key === "total_bytes"
                ? t(
                    "1 MiB = 1,048,576 bytes. Text snapshots still have a 16 MiB transport ceiling.",
                    "1 MiB 等于 1,048,576 字节。文本快照仍有 16 MiB 传输保护。",
                  )
                : "";
            return field(label, id, input, note);
          })
          .join("") +
        "</fieldset>",
    )
    .join("");
  dialog(
    t("Permissions & limits", "权限与限制"),
    '<form id="limits-form" class="form">' +
      hint(
        t(
          "Zero removes the policy limit except for invitations. Zero hours enables an explicit until-revoked MCP grant or a phone session until disconnect. Existing grants are not extended.",
          "除一次性邀请外，填 0 表示取消该项业务上限。时长填 0 后，可在授权时选择永久 MCP 授权或手机直至断开。已有授权不会自动延期。",
        ),
      ) +
      body +
      '<p class="subtext">' +
      t(
        "Changing limits applies to the entire hub. It does not remove file protections, provider limits or the one-step-per-worker rule. Changing device caps does not disconnect existing devices.",
        "设置对整个总控生效。文件保护、模型服务商限制和每台设备同时执行一步的规则保留。调低设备上限不会踢掉已接入的设备。",
      ) +
      "</p></form>",
    button(t("Reset form", "恢复默认值"), "reset-limits") +
      cancel() +
      submit(t("Save", "保存"), "limits-form"),
  );
  const form = $("#limits-form");
  on("reset-limits", () => {
    for (const k of Object.keys(names)) $("#limit-" + k).value = defaults[k];
    notify(
      t("Review the defaults and save to apply.", "已填入默认值，保存后生效。"),
    );
  });
  bindForm("#limits-form", async () => {
    const values = {};
    const changes = [];
    for (const [k, label] of Object.entries(names)) {
      const n = $("#limit-" + k).valueAsNumber;
      if (n !== previous[k]) {
        values[k] = n;
        changes.push(label + " " + previous[k] + " → " + n);
      }
    }
    if (!changes.length) {
      $("#sheet").close();
      return;
    }
    if (
      !(await confirmDialog(
        t("Apply hub limits?", "确认调整总控限制？"),
        changes.join(" · "),
        t("Apply", "应用"),
      )) ||
      !form.isConnected
    )
      return;
    ctx.board.limits = await api("limits", { values, previous });
    $("#sheet").close();
    await ctx.refresh();
    notify(t("Limits saved.", "限制已保存。"));
  });
});
