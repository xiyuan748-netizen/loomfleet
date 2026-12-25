import {
  $,
  activeNodes,
  api,
  boxIcon,
  button,
  confirmDialog,
  ctx,
  dialog,
  displayPolicy,
  fmt,
  h,
  hint,
  icon,
  maybe,
  nodeName,
  notify,
  on,
  option,
  recipe,
  t,
  timestamp,
} from "./common.js";
import "./invitations.js";

const tag = (label) => `<span class="tag">${h(label)}</span>`;
const workerStates = {
  available: t("Available", "空闲"),
  busy: t("Busy", "忙碌"),
  offline: t("Offline", "离线"),
  paused: t("Paused", "已暂停"),
};
// Pausing prevents new assignments. A result may still be in flight, even
// after a missed heartbeat, so these filters deliberately overlap.
const matchesState = {
  available: (n) => n.online && !n.paused && !n.busy,
  busy: (n) => n.busy,
  offline: (n) => !n.online,
  paused: (n) => n.paused,
};
export function pauseLabel(n) {
  return n.busy
    ? t("Paused · awaiting result", "已暂停 · 待回传")
    : workerStates.paused;
}
function statusLabel(n) {
  if (n.paused) return pauseLabel(n);
  if (!n.online)
    return n.busy
      ? t("Offline · awaiting result", "离线 · 待回传")
      : workerStates.offline;
  return n.busy ? workerStates.busy : workerStates.available;
}
const checks = {
  missing: t("Version not reported", "版本未上报"),
  different: t("Version differs from hub", "版本与总控不同"),
  display: t("Check Mac display", "Mac 常亮待确认"),
};
function versionCheck(id, n) {
  if (id === ctx.board.local) return "";
  const version = n.version?.trim();
  if (!version) return "missing";
  return version !== ctx.board.version ? "different" : "";
}
function macDisplay(n) {
  if (n.os !== "Darwin" || !n.online) return "";
  return displayPolicy(n) || t("Display not reported", "常亮未上报");
}
const osName = (n) => (n.os === "Darwin" ? "macOS" : n.os);
function workerCard([id, n]) {
  const engines = (n.engines || []).filter((k) => k !== "builtin");
  const send =
    n.online && !n.paused && engines.includes("opencode")
      ? button(
          t("Use OpenCode", "交给 OpenCode"),
          "use-opencode",
          "run",
          "small primary",
          id,
          `aria-label="${h(t("Use OpenCode on ", "交给 OpenCode · ") + nodeName(id))}"`,
        )
      : "";
  const review = versionCheck(id, n);
  const display = macDisplay(n);
  const version = n.version?.trim()
    ? (n.online ? "v" : t("Last v", "上次 v")) + n.version.trim()
    : "";
  const specs = [
    osName(n),
    n.arch,
    n.cpu ? n.cpu + t(" cores", " 核") : "",
    version,
  ]
    .filter(Boolean)
    .join(" · ");
  return `<section class="card worker-card"><div class="between wrap"><span class="live ${n.online && !n.paused ? "" : "off"}"><i></i>${statusLabel(n)}</span>${maybe(id === ctx.board.local, tag(t("Hub", "总控")))}${maybe(n.invitation, `<code class="worker-code" title="${t("Invitation reference", "邀请编号")}">${h(n.invitation)}</code>`)}</div>
 <div class="line">${boxIcon("devices", n.online ? "indigo" : "muted")}<div class="row-copy"><h2 title="${h(nodeName(id))}">${h(n.name)}</h2><small>${h(specs || "—")}</small></div></div>
 <div class="tags">${maybe(n.paused && !n.online, tag(workerStates.offline))}${maybe(review, `<span class="tag needs-check">${checks[review]}</span>`)}${engines.map(tag).join("") || tag(t("Local tools only", "仅本地工具"))}${tag((n.recipes?.length || 0) + t(" tools", " 个工具"))}${maybe(display, tag(display))}</div>
 <div class="between wrap"><small>${h(timestamp(n.last, true))}</small><div class="actions wrap">${send}${button(t("Manage", "管理"), "worker", "settings", "small", id, `aria-label="${h(t("Manage ", "管理 ") + nodeName(id))}"`)}</div></div>
 </section>`;
}
export function devices(title) {
  const prompt = t(
    "Name, tool, version or invitation",
    "名称、工具、版本或邀请编号",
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
    <select id="worker-check" aria-label="${t("Version or display check", "版本与常亮筛选")}">${option("", t("All versions & displays", "全部版本与常亮状态"))}${Object.entries(
      checks,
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
    status = $("#worker-status").value,
    check = $("#worker-check").value;
  const q = query.value.trim().normalize("NFC").toLowerCase();
  const rows = nodes.filter(([id, n]) => {
    if (status && !matchesState[status](n)) return false;
    if (check === "display") {
      if (!macDisplay(n) || n.awake === "on") return false;
    } else if (check && versionCheck(id, n) !== check) return false;
    if (!q) return true;
    const tools = n.recipes || [];
    return [
      id,
      n.name,
      osName(n),
      n.arch,
      n.version,
      n.version ? "v" + n.version.trim() : "",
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
  $("#worker-check").value = "";
  const query = $("#worker-query");
  query.value = "";
  query.dispatchEvent(new Event("input"));
  query.focus();
});

function updateSteps(n) {
  const mac = n.os === "Darwin";
  const steps = [
    t(
      "The hub cannot install updates. Pause this worker and wait for its last result. Keep its identity and check queue deadlines.",
      "总控不能远程安装。先暂停这台设备接单，等任务回传，留意排队期限。不要撤销设备。",
    ),
    t(
      "On that computer, close the old program. Back up the profile and open the new build under the same account. Use the same profile for 0.3 and later.",
      "在执行端退出旧程序，备份配置。用原账户打开新版。0.3 及以后沿用原配置。",
    ),
    mac
      ? t(
          "For a portable Loomfleet 0.2 Mac, choose Import the worker and reselect allowed models. AgentMesh uses a separate identity.",
          "若是 Loomfleet 0.2 便携版，选「导入执行端身份」并重新勾选允许的模型。AgentMesh 使用独立身份。",
        )
      : "",
    mac
      ? t(
          "In the Mac app menu, check Keep Display On While Hosting or Working. The hub can show the request, not the physical screen.",
          "在 Mac 的 Loomfleet 菜单检查「运行总控或执行端时保持屏幕常亮」。总控显示常亮请求，无法检测屏幕是否实际亮着。",
        )
      : "",
    t(
      "Verify the same worker ID, version and model access before resuming. Never run both copies together.",
      "核对原设备编号、新版本和模型权限，再恢复接单。不要同时运行新旧两份程序。",
    ),
  ];
  return `<details class="worker-guide"><summary>${mac ? t("Update this Mac or check its display", "如何升级这台 Mac 或检查常亮") : t("How to update this worker", "如何升级这台设备")}</summary>
    <ol>${steps
      .filter(Boolean)
      .map((step) => `<li>${h(step)}</li>`)
      .join("")}</ol></details>`;
}

function activity(n) {
  if (n.busy)
    return n.paused
      ? t(
          "New assignments paused. Keep the worker running until the result arrives.",
          "已暂停接单，仍在等任务回传。请保持执行端运行。",
        )
      : t(
          "Awaiting a result. Pause new work and wait for the result before updating.",
          "正在等待回传。升级前先暂停接单，等任务完成。",
        );
  if (!n.online)
    return t(
      "Offline. Confirm the local state before updating.",
      "设备离线。升级前请在执行端确认任务状态。",
    );
  if (n.paused)
    return t(
      "Paused. No active assignments on the hub. Check for unsent results on the worker before quitting.",
      "已暂停接单，总控上没有该设备正在执行的任务。退出前请在本机确认没有待回传的结果。",
    );
  return "";
}

function properties(id, n) {
  const pairs = [
    [t("Worker ID", "设备编号"), id],
    [
      t("Status", "状态"),
      [statusLabel(n), n.paused && !n.online && workerStates.offline]
        .filter(Boolean)
        .join(" · "),
    ],
    ...(n.invitation
      ? [[t("Invitation reference", "邀请编号"), n.invitation]]
      : []),
    [
      t("System", "操作系统"),
      [n.os === "Darwin" ? "macOS" : n.os, n.arch].filter(Boolean).join(" · "),
    ],
    [
      n.online ? t("Version", "版本") : t("Last version", "上次版本"),
      n.version?.trim() || t("Not reported", "未上报"),
    ],
    ...(versionCheck(id, n)
      ? [[t("Hub version", "总控版本"), ctx.board.version]]
      : []),
    ...(macDisplay(n) ? [[t("Mac display", "Mac 屏幕"), macDisplay(n)]] : []),
    [t("Last contact", "最近连接"), timestamp(n.last)],
    [
      t("Agents", "Agent"),
      (n.engines || []).filter((k) => k !== "builtin").join(", "),
    ],
    [t("Skills", "技能"), (n.skills || []).join(", ")],
  ];
  return `<dl class="properties">${pairs.map(([k, v]) => `<div><dt>${k}</dt><dd>${h(v || "—")}</dd></div>`).join("")}</dl>
 <h3>${t("Available tools", "可用工具")}</h3><div class="tags">${(n.recipes || []).map((r) => tag(recipe(r))).join("")}</div>`;
}

// Update the non-interactive parts only. Keep focus and an expanded guide
// intact while the original identity reconnects with new capabilities.
export function refreshWorker(replace) {
  const view = $("#sheet[open] #worker-info");
  if (!view) return;
  const id = view.dataset.worker;
  const n = ctx.board.nodes[id];
  if (!n || n.revoked) {
    $("#sheet").close();
    notify(t("This worker is no longer paired.", "这台设备的配对已撤销。"));
    return;
  }
  const message = activity(n);
  const progress = $("#worker-progress");
  replace(progress, message ? hint(message, n.busy ? "warn" : "info") : "");
  progress.hidden = !message;
  replace(view, properties(id, n));
  const title = $("#sheet-title");
  const name = nodeName(id);
  if (title.textContent !== name) title.textContent = name;
  const btn = $("#sheet [data-do=disable]");
  if (!btn.hasAttribute("aria-busy")) {
    // Never turn a focused Pause control into Resume during a refresh.
    const changed = (btn.dataset.pause === "true") === !!n.paused;
    if (changed && !btn.disabled)
      notify(
        t(
          "Dispatch changed in another window. Reopen this worker to change it again.",
          "其他窗口已更改接单状态。请重新打开设备再操作。",
        ),
      );
    btn.disabled = changed;
  }
}

on("worker", (id) => {
  const n = ctx.board.nodes[id];
  if (!n || n.revoked) return;
  const local = id === ctx.board.local;
  const message = activity(n);
  const body = `<div id="worker-progress" role="status" ${message ? "" : "hidden"}>${message ? hint(message, n.busy ? "warn" : "info") : ""}</div>
    ${local ? "" : updateSteps(n)}
    <div id="worker-info" class="stack" data-worker="${h(id)}">${properties(id, n)}</div>
    ${!local ? button(t("Worker permissions", "设备权限"), "worker-policy", "lock", "", id) : ""}`;
  const sheet = dialog(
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
        `data-pause="${!n.paused}"`,
      ) +
      button(t("Grant access", "工作区授权"), "grant", "lock", "primary", id),
  );
  const scroll = sheet.querySelector(".dialog-body");
  scroll.tabIndex = 0;
  scroll.setAttribute("role", "region");
  scroll.setAttribute("aria-labelledby", "sheet-title");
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
on("disable", async (id, btn) => {
  await api("disable", { id, paused: btn.dataset.pause === "true" });
  if (btn.isConnected) $("#sheet").close();
  await ctx.refresh();
});

const policyLabels = {
  probe: t("Connectivity checks", "连通性检查"),
  inputs: t(
    "Receive selected files and file jobs",
    "接收所选文件和文件工具任务",
  ),
  memory: t("Accept jobs with project notes", "接收含项目记忆的任务"),
  verification: t(
    "Verify staged changes using file tools",
    "使用文件工具验证待交付修改",
  ),
  automatic: t("Join automatic delivery jobs", "参与自动交付任务"),
  phone: t("Accept phone jobs", "接收手机任务"),
  report: t("Analysis", "分析报告"),
  single: t("Solo edits", "单人修改"),
  team: t("Team jobs", "团队任务"),
  proposal: t("Review MCP patches", "审核 MCP 补丁"),
  search: t("Public web search", "公开网页搜索"),
  list_files: t("List files", "列出文件"),
  get_structure: t("View structure", "查看结构"),
  read_file: t("Read files", "读取文件"),
  search_code: t("Search code", "搜索代码"),
  preview: t("Preview", "预览"),
  get_diff: t("Read diffs", "查看差异"),
  get_logs: t("Read logs", "读取日志"),
  screenshot: t("Screenshots", "查看截图"),
  apply_patch: t("Propose patches", "提出补丁"),
  run_tests: t("Request tests", "请求测试"),
};

const policyForms = new WeakMap();
on("worker-policy", async (id) => {
  const origin = $("#worker-info");
  const views = await api("worker_policy", { id });
  if (!origin?.isConnected || !$("#sheet").open) return;
  const v = views[id];
  const groups = new Map();
  for (const key of v.options) {
    const [kind, name, action] = key.split(":");
    const group =
      kind === "agent"
        ? "Agent · " + name
        : kind === "mcp"
          ? "MCP"
          : kind === "recipes"
            ? t("File tools", "文件工具")
            : kind === "skills"
              ? t("Skills", "技能")
              : t("Dispatch", "派单");
    const label =
      kind === "recipes" || kind === "skills"
        ? name
        : policyLabels[action || name || kind];
    if (!groups.has(group)) groups.set(group, []);
    groups
      .get(group)
      .push(
        `<label><input type="checkbox" name="permission" value="${h(key)}" ${v.selected.includes(key) ? "checked" : ""}> ${h(label)}</label>`,
      );
  }
  const count = Object.keys(views).length;
  const sheet = dialog(
    t("Permissions · ", "设备权限 · ") + v.name,
    hint(
      t(
        "Only locally enabled capabilities are available. MCP still requires a workspace grant. Revoking a permission stops affected active runs. Newly detected capabilities start disabled after saving.",
        "仅可分配设备已开放的能力。MCP 仍需工作区授权。撤权会停止受影响的运行中任务。保存后新增能力默认关闭。",
      ),
    ) +
      `<div id="policy-form" class="stack">${Array.from(groups, ([name, items]) => `<fieldset class="stack"><legend>${h(name)}</legend>${items.join("")}</fieldset>`).join("")}
   ${hint(t("Search queries go to external services. If search is absent, update the worker and delegate search in Agent settings.", "搜索词会发送给外部服务。若没有搜索选项，请升级执行端并在 Agent 设置中允许委托搜索。"), "warn")}
   ${count > 1 ? `<label><input type="checkbox" id="policy-all"> ${t("Replace permissions on all paired workers", "覆盖全部已配对子设备的权限")} (${count})</label>` : ""}</div>`,
    button(t("Clear selection", "清空选择"), "clear-policy") +
      button(
        t("Save permissions", "保存权限"),
        "save-policy",
        "lock",
        "primary",
        id,
      ),
  );
  policyForms.set(sheet.querySelector("#policy-form"), views);
});
on("clear-policy", () => {
  for (const box of document.querySelectorAll("#policy-form [name=permission]"))
    box.checked = false;
});
on("save-policy", async (id) => {
  const form = $("#policy-form");
  const views = policyForms.get(form);
  const all = !!$("#policy-all")?.checked;
  const keys = all ? Object.keys(views) : [id];
  const previous = Object.fromEntries(
    keys.map((key) => [key, views[key].previous]),
  );
  const selected = Array.from(
    form.querySelectorAll("[name=permission]:checked"),
    (box) => box.value,
  );
  if (
    all &&
    !(await confirmDialog(
      t("Replace all worker permissions?", "覆盖所有子设备权限？"),
      t(
        "Every paired worker, including offline workers, will keep only matching selected capabilities. Other permissions will be removed.",
        "所有已配对设备（含离线）仅保留本次勾选且设备支持的能力，其他权限将被移除。",
      ),
      t("Replace", "确认覆盖"),
      true,
    ))
  )
    return;
  const result = await api("worker_policy", { id, selected, all, previous });
  if (form.isConnected) $("#sheet").close();
  notify(
    t(
      `Updated ${result.updated} workers. Stopped ${result.stopped} runs.`,
      `已更新 ${result.updated} 台设备，停止 ${result.stopped} 个任务。`,
    ),
  );
});
