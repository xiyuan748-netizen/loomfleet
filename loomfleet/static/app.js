import {
  $,
  all,
  api,
  activeNodes,
  button,
  boxIcon,
  chip,
  ctx,
  displayError,
  empty,
  fmt,
  goals,
  h,
  hasSession,
  hint,
  icon,
  iconBtn,
  maybe,
  modes,
  notify,
  nodeName,
  on,
  option,
  recipe,
  recipeNames,
  stateNames,
  stem,
  t,
  theme,
  timestamp,
  zh,
  confirmDialog,
} from "./common.js";
import { preferences, create, budgetCard } from "./forms.js";
import {
  devices,
  refreshDevices,
  refreshWorker,
  pauseLabel,
} from "./workers.js";
import { detail, refreshDetail } from "./reports.js";
import { queueLine, queueNotice, queueTime, taskError } from "./queue.js";
import "./pair-phone.js";

const labels = {
  home: t("Overview", "工作台"),
  tasks: t("Task history", "任务记录"),
  devices: t("Workers", "设备"),
  settings: t("Settings", "设置"),
};
const brand = () =>
  `<div class="brand"><img src="/mark.svg" width="34" height="34" alt="">Loomfleet</div>`;
const title = (name, desc, right = "") =>
  `<div class="title-row"><div><h1>${h(name)}</h1><p>${h(desc)}</p></div><div class="actions">${right}</div></div>`;
const createTask = () =>
  button(t("New task", "新建任务"), "create", "plus", "primary");
function sidebar() {
  const b = ctx.board;
  $("#side").innerHTML =
    `${brand()}<nav aria-label="${t("Main navigation", "主导航")}">${Object.entries(
      labels,
    )
      .map(
        ([page, label]) =>
          `<button type="button" data-do="nav" data-key="${page}" ${ctx.page === page ? 'aria-current="page"' : ""}>${icon(page, 19)}<span>${label}</span></button>`,
      )
      .join("")}</nav>
 <div class="rail-bottom"><div class="identity">${boxIcon("lock", "green")}<div><b>${t("Private hub", "本地总控")}</b><small>${h(b?.version ? "v" + b.version : "Loomfleet")}</small></div></div><button type="button" class="quiet" data-do="signout">${t("Lock console", "锁定控制台")}</button></div>`;
}
function top(connected = true) {
  const b = ctx.board;
  $("#top").innerHTML =
    `<div class="workspace">${brand()}<button type="button" class="quiet" data-do="nav" data-key="settings" title="${h(b?.project)}">${icon("folder", 17)}<span>${h(stem(b?.project))}</span>${icon("down", 14)}</button></div>
 <div class="actions"><span class="live ${connected ? "" : "off"}"><i></i>${connected ? t("Connected", "已连接") : t("Disconnected", "连接中断")}</span>
 ${button(t("中文", "EN"), "language", "", "ghost lang")}${iconBtn(theme() ? t("Light mode", "浅色模式") : t("Dark mode", "深色模式"), "theme", theme() ? "sun" : "moon")}
 </div>`;
}
function taskRow(r) {
  const tool = r.mode === "recipe" ? recipe(r.recipe) : modes[r.mode] || r.mode;
  const entry = r.queue || (r.status === "working" && ctx.board.waiting[r.id]);
  const badge = entry?.running === 0 && !r.held ? { status: "queue" } : r;
  const message =
    queueLine(entry, !r.queue) ||
    (r.error?.startsWith("Queue deadline reached: ") && taskError(r.error));
  const spec = recipeNames[r.recipe];
  const glyph =
    spec?.[2] ||
    (r.mode === "probe" ? "pulse" : r.mode === "team" ? "team" : "file");
  const count = r.file_count
    ? t(
        fmt(r.file_count) + " file" + (r.file_count === 1 ? "" : "s"),
        fmt(r.file_count) + " 个文件",
      )
    : t("No input files", "无输入文件");
  return `<button class="task-row" type="button" data-do="detail" data-key="${h(r.id)}">
 ${boxIcon(glyph, r.mode === "recipe" ? "teal" : "indigo")}
 <span class="row-copy"><b>${h(goals(r))}</b><small>${h(message || tool + " · " + count)}${r.other_project ? " · " + t("Other project", "其他项目") : ""}</small>${r.queue ? `<small class="queue-time">${h(queueTime(entry, true))}</small>` : ""}</span>
 ${chip(badge)}<time>${h(timestamp(r.created, true))}</time>${icon("right", 16)}</button>`;
}

function workerRow([id, n]) {
  const agents = (n.engines || []).filter((k) => k !== "builtin");
  return `<button type="button" class="worker-mini" data-do="worker" data-key="${h(id)}">
 <span class="pc ${n.online && !n.paused ? "online" : ""}">${icon("devices", 19)}<i></i></span>
 <span class="row-copy"><b>${h(nodeName(id))}</b><small>${h([n.os === "Darwin" ? "macOS" : n.os, agents.length ? agents.join(", ") : n.online ? t("Local tools", "本地工具") : t("Offline", "离线")].filter(Boolean).join(" · "))}</small></span>
 ${maybe(id === ctx.board.local, `<span class="tag">${t("Hub", "总控")}</span>`)}
 ${maybe(n.paused, `<span class="tag">${pauseLabel(n)}</span>`)}${icon("right", 15)}</button>`;
}
const cardHeader = (title, tools = "") =>
  `<div class="card-head"><h2>${h(title)}</h2>${tools}</div>`;
function metric(name, value, iconName, tone, action, key, note = "") {
  return `<button type="button" class="metric" data-do="${action}" data-key="${key}"><span class="metric-label">${h(name)}</span>${boxIcon(iconName, tone)}<strong>${h(value)}${note ? `<small>${h(note)}</small>` : ""}</strong></button>`;
}
function welcome() {
  return `<div class="welcome">
 <div class="sample-visual" aria-hidden="true">
 <div class="sample-sheet"><div>${icon("table", 16)}<b>orders.csv</b></div><table><thead><tr><th>ID</th><th>${t("Units", "数量")}</th><th>${t("Region", "区域")}</th></tr></thead><tbody><tr><td>1001</td><td>3</td><td>East</td></tr><tr><td>1002</td><td class="issue">—</td><td>North</td></tr><tr><td>1003</td><td>4</td><td class="issue">—</td></tr></tbody></table></div><span>${icon("search", 24)}</span>
 </div>
 <div class="sample-copy"><span class="kicker">${t("First task", "首次体验")}</span><h3>${t("Spot missing data in a sample order sheet", "试着找出订单表里的缺失数据")}</h3>
 <p>${t("See a worker check four example orders and return a report. Your project stays untouched.", "让设备检查四条示例订单并返回报告。体验过程不会读取或改动你的项目。")}</p>
 ${button(t("Run sample check", "运行示例质检"), "sample", "run", "primary")}</div></div>`;
}
function home() {
  const b = ctx.board;
  const nodes = activeNodes();
  const online = nodes.filter(([, n]) => n.online);
  const shown = nodes
    .sort((a, c) => Number(c[1].online) - Number(a[1].online))
    .slice(0, 4);
  const active = (b.counts.working || 0) + (b.counts.merging || 0);
  const paused = maybe(
    b.paused,
    `<div class="alertbar">${icon("pause")}${t("Dispatch paused. Running tasks will continue.", "队列已暂停，正在执行的任务仍会继续。")}${button(t("Resume", "继续派单"), "pause", "run", "small")}</div>`,
  );
  const quick = ["table-audit", "editorial", "duplicates"]
    .map((name, index) => {
      const [label, info, i] = recipeNames[name];
      return `<button type="button" class="quick" data-do="create" data-key="${name}">${boxIcon(i, ["teal", "indigo", "orange"][index])}<span class="row-copy"><b>${label}</b><small>${info}</small></span>${icon("up", 17)}</button>`;
    })
    .join("");
  const phone = button(
    b.mobile
      ? t("Phone access on", "手机控制已开启")
      : t("Phone control", "手机控制"),
    "phone",
    "phone",
    b.mobile ? "phone-on" : "",
  );
  return `${title(labels.home, t("Coordinate work across your computers.", "在一处派发任务、查看进度和验收交付。"), phone + createTask())}${paused}
 <div class="metrics">
 ${metric(t("Online workers", "在线设备"), fmt(online.length), "devices", "teal", "nav", "devices", " / " + fmt(nodes.length))}
 ${metric(t("In progress", "进行中"), fmt(active), "pulse", "indigo", "filter", "working")}
 ${metric(t("Awaiting review", "待确认"), fmt(b.counts.ready), "clock", "orange", "filter", "ready")}
 ${metric(t("Completed", "已完成"), fmt(b.counts.done), "verified", "green", "filter", "done")}
 </div>
 ${queueNotice()}
 <section aria-label="${t("Quick actions", "常用工具")}"><div class="section-head"><h2>${t("Quick tools", "常用工具")}</h2>${button(t("All tools", "全部工具"), "create", "layers", "ghost small")}</div>
 <div class="quick-grid">${quick}</div></section>
 <div class="split">
 <section class="card recent">${cardHeader(t("Recent tasks", "最近任务"), button(t("View all", "查看全部"), "nav", "arrow", "ghost small", "tasks"))}
 ${b.recent.length ? `<div class="rows">${b.recent.slice(0, 6).map(taskRow).join("")}</div>` : welcome()}</section>
 <div class="stack">
 <section class="card">${cardHeader(t("Workers", "执行设备"), button(t("Invite", "邀请"), "invite", "plus", "small"))}
 <div class="worker-list">${shown.map(workerRow).join("")}</div>
 ${maybe(nodes.length > shown.length, button(t("All workers", "全部设备"), "nav", "arrow", "ghost small", "devices"))}
 </section>
 ${budgetCard(b.budget)}
 </div>
 </div>`;
}
function historyFrame() {
  return `${title(labels.tasks, t("Search across projects or filter by status.", "按任务名称、编号或状态查找历史记录。"), createTask())}
 <section class="card"><div class="filters"><label class="search">${icon("search")}<input id="query" type="search" aria-label="${t("Search tasks", "搜索任务")}" placeholder="${t("Search tasks", "搜索任务")}" value="${h(ctx.search)}"></label>
 <select id="filter" aria-label="${t("Status", "任务状态")}">${option("", t("All statuses", "全部状态"))}${option("queued", t("In queue", "排队中"), ctx.filter === "queued")}${["working", "ready", "done", "failed", "cancelled", "merging"].map((k) => option(k, stateNames[k], ctx.filter === k)).join("")}</select></div>
 <div id="history-list" aria-busy="true"></div></section>`;
}
let historyRequest = 0;
async function showHistory() {
  const id = ++historyRequest;
  const el = $("#history-list");
  if (!el) return;
  try {
    const p = await api("browse_history", {
      filter: ctx.filter,
      q: ctx.search,
      offset: ctx.offset,
      limit: ctx.limit,
    });
    if (!el.isConnected || id !== historyRequest) return;
    if (ctx.filter === "queued") ctx.offset = p.offset;
    el.classList.toggle("in-queue", ctx.filter === "queued");
    const rows = p.runs.map(taskRow).join("");
    const next = p.offset + p.runs.length;
    const range = p.total
      ? `${fmt(p.offset + 1)}–${fmt(next)} / ${fmt(p.total)}`
      : "0";
    const pagination = `<div class="pagination"><span>${range}</span><div class="actions">${button(t("Previous", "上一页"), "page", "", "small", "-1", ctx.offset ? "" : "disabled")}${button(t("Next", "下一页"), "page", "", "small", "1", next >= p.total ? "disabled" : "")}</div></div>`;
    const output =
      (rows ||
        empty(
          t("No matching tasks", "没有匹配的任务"),
          t(
            "Try a different search or create a task.",
            "请更改筛选条件或创建任务。",
          ),
          "tasks",
        )) + pagination;
    if (el.dataset.ver !== String(id) && el.innerHTML !== output)
      replace(el, output);
    el.setAttribute("aria-busy", "false");
  } catch (error) {
    displayError(el, error);
  }
}

function replace(el, markup) {
  if (el._last === markup) return;
  const last = document.activeElement;
  const restore = last && el.contains(last) && last.dataset.do;
  el.innerHTML = markup;
  el._last = markup;
  if (restore)
    [...el.querySelectorAll("[data-do]")]
      .find(
        (b) =>
          b.dataset.do === last.dataset.do &&
          b.dataset.key === last.dataset.key,
      )
      ?.focus({ preventScroll: true });
}
function connected(flag) {
  const el = $("#network");
  if (!flag) {
    el.hidden = false;
    el.textContent = t(
      "Hub connection lost. Reconnecting…",
      "总控连接中断，正在重新连接…",
    );
  } else el.hidden = true;
}
function locked() {
  ctx.board = null;
  for (const d of all("dialog[open]")) d.close();
  $("#side").innerHTML = brand();
  $("#top").innerHTML = button(t("中文", "EN"), "language", "", "ghost");
  const main = $("#main");
  main.setAttribute("aria-busy", "false");
  main.innerHTML = `<section class="card login">${boxIcon("lock")}<h1>${t("Console locked", "控制台已锁定")}</h1><p>${t("Open the console again on the controller computer, or run this command in its terminal.", "在总控电脑上重新打开控制台，或在终端运行以下命令。")}</p><code>loomfleet panel</code></section>`;
}
let timer;
let generation = 0;
let initialized = false;
async function refresh(force = false) {
  clearTimeout(timer);
  if (!hasSession()) {
    locked();
    return;
  }
  const seq = ++generation;
  let success = false;
  try {
    const b = await api("board");
    if (seq !== generation) return;
    const initial = !ctx.board;
    ctx.board = b;
    success = true;
    connected(true);
    const main = $("#main");
    main.setAttribute("aria-busy", "false");
    if (force || initial || !initialized) {
      sidebar();
      initialized = true;
    }
    if (
      force ||
      initial ||
      !$("#top .live") ||
      $("#top .live").classList.contains("off") ||
      $("#top .workspace button")?.title !== b.project
    )
      top();
    document.title = labels[ctx.page] + " · Loomfleet";
    if (ctx.page === "home") replace(main, home());
    if (ctx.page === "devices") {
      if (!$("#worker-query")) {
        main._last = "";
        main.innerHTML = devices(title);
        $("#worker-query").oninput = () => refreshDevices(replace);
        $("#worker-status").onchange = () => refreshDevices(replace);
        $("#worker-check").onchange = () => refreshDevices(replace);
      }
      refreshDevices(replace);
    }
    refreshWorker(replace);
    if (ctx.page === "settings" && (force || initial || !$("#settings-form"))) {
      main._last = "";
      const view = await preferences(title);
      if (seq !== generation) return;
      main.innerHTML = view.markup;
      view.bind();
    } else if (
      ctx.page === "settings" &&
      $(".budget") &&
      !$(".budget").contains(document.activeElement)
    ) {
      const budget = $(".budget");
      if (budget.dataset.stats !== JSON.stringify(b.budget)) {
        budget.outerHTML = budgetCard(b.budget);
        $(".budget").dataset.stats = JSON.stringify(b.budget);
      }
    }
    if (ctx.page === "tasks") {
      if (force || initial || !$("#history-list")) {
        main._last = "";
        main.innerHTML = historyFrame();
        let typing;
        $("#query").oninput = (e) => {
          ctx.search = e.target.value;
          ctx.offset = 0;
          ++historyRequest;
          clearTimeout(typing);
          typing = setTimeout(showHistory, 220);
        };
        $("#filter").onchange = (e) => {
          ctx.filter = e.target.value;
          ctx.offset = 0;
          showHistory();
        };
      }
      await showHistory();
    }
    if (ctx.run) await refreshDetail();
  } catch (error) {
    if (seq !== generation) return;
    if (!hasSession()) {
      locked();
      return;
    }
    if (success) {
      notify(error.message, true);
      console.error(error);
    } else {
      top(false);
      connected(false);
      if (!ctx.board) {
        const main = $("#main");
        main._last = "";
        main.innerHTML = `<div class="card login">${boxIcon("devices", "orange")}<h1>${t("Waiting for the hub", "正在等待总控连接")}</h1><p>${t("Keep Loomfleet running on this computer.", "请保持本机总控运行。")}</p>${button(t("Retry", "重新连接"), "refresh", "refresh")}</div>`;
      }
    }
  } finally {
    if (seq === generation && hasSession() && !document.hidden) {
      const busy =
        ctx.board?.counts?.working || ctx.board?.counts?.merging || ctx.run;
      timer = setTimeout(
        () => refresh(),
        success ? (busy ? 1900 : 6000) : 4000,
      );
    }
  }
}
ctx.refresh = refresh;
async function navigate(page) {
  if (!Object.hasOwn(labels, page)) return;
  ctx.page = page;
  if (page !== "tasks") {
    ctx.search = "";
    ctx.filter = "";
    ctx.offset = 0;
  }
  for (const el of all("dialog[open]")) el.close();
  window.scrollTo(0, 0);
  await refresh(true);
  $("#main").focus({ preventScroll: true });
}
on("nav", navigate);
on("refresh", () => refresh(true));
on("filter", (value) => {
  ctx.filter = value;
  ctx.search = "";
  ctx.offset = 0;
  return navigate("tasks");
});
on("page", (step) => {
  ctx.offset = Math.max(0, ctx.offset + Number(step) * ctx.limit);
  return showHistory();
});
on("language", () => {
  const code = zh ? "en" : "zh";
  localStorage.setItem("lang", code);
  location.replace("/?" + code);
});
on("theme", () => {
  ctx.theme = theme() ? "light" : "dark";
  localStorage.setItem("theme", ctx.theme);
  theme();
  top();
});
on("signout", () => {
  api("lock").catch(() => {});
  sessionStorage.removeItem("hub-access");
  generation++;
  clearTimeout(timer);
  locked();
});
on("create", (key) => create(key));
on("use-opencode", (id) => create("", id));
on("detail", detail);
on("sample", async () => {
  const result = await api("sample");
  await detail(result.id);
  await refresh();
});
on("pause", async () => {
  if (
    !ctx.board.paused &&
    !(await confirmDialog(
      t("Pause new assignments?", "暂停派单？"),
      t(
        "Running tasks continue. Queued jobs still have deadlines.",
        "执行中的任务会继续。排队任务仍有等待期限。",
      ),
      t("Pause", "暂停派单"),
    ))
  )
    return;
  await api("pause");
  await refresh(true);
});
$("#sheet").addEventListener("close", () => {
  if (!$("#sheet").open) ctx.run = "";
});
document.addEventListener("visibilitychange", () => {
  clearTimeout(timer);
  if (!document.hidden) refresh();
});
window
  .matchMedia("(prefers-color-scheme: dark)")
  .addEventListener("change", () => {
    theme();
    if (ctx.board) top();
  });
refresh(true);
