import {
  $,
  all,
  api,
  bindForm,
  boxIcon,
  button,
  confirmDialog,
  ctx,
  dialog,
  field,
  guard,
  h,
  hasSession,
  hint,
  icon,
  iconBtn,
  maybe,
  notify,
  on,
  submit,
  t,
  theme,
  timestamp,
  zh,
} from "./common.js";

const main = $("#main");
let prev = "";
let timer;
let done = false;
let sequence = 0;
const pick = () =>
  button(t("Choose invitation", "选择邀请文件"), "choose", "folder");

function header() {
  $("#masthead nav").innerHTML =
    button(t("中文", "English"), "language", "language", "lang ghost") +
    iconBtn(
      t("Change appearance", "切换外观"),
      "theme",
      theme() ? "sun" : "moon",
    );
}
header();

function start(state) {
  const running = state.demo === "running";
  const demos = {
    idle: [
      t("Try a local demo", "先在本机试跑"),
      t(
        "Simulate three workers with sample files. No account required.",
        "用示例文件模拟三台执行端，无需注册或模型账号。",
      ),
    ],
    running: [
      t("Testing three workers…", "正在测试三个执行端…"),
      t(
        "Each worker checks the same file and returns a verified inventory.",
        "每个执行端都要核对同一份文件，交回校验过的清单。",
      ),
    ],
    done: [
      t("Three workers passed", "三个执行端均通过校验"),
      t(
        "All three inventories matched. The temporary demo has been removed.",
        "三份清单与样本一致。临时演示数据已经清理。",
      ),
    ],
    failed: [
      t("Demo did not finish", "演示未完成"),
      t(
        "Check the terminal and run local diagnostics before trying again.",
        "查看终端提示，运行本机诊断后重试。",
      ),
    ],
  };
  const [title, detail] = demos[state.demo];
  const hub = state.role === "hub";
  main.innerHTML = `<header class="hello"><h1>${t("How will you use this computer?", "这台电脑负责什么？")}</h1>
    <p>${t("Keep the project on one computer. Invite others to take on tasks.", "把项目留在一台电脑上，邀请其他电脑分担任务。")}</p></header>
    <div class="routes">
      <section class="card route">
        ${boxIcon("layers")}
        <h2>${t("Manage the project", "管理项目")}</h2>
        <p>${t("Choose files, assign work and review the results from this computer.", "在这里选文件、分配任务，集中查看和确认结果。")}</p>
        ${button(t("Start a hub", "启动总控"), "hub", "arrow", "primary")}
      </section>
      <section class="card route" id="drop">
        ${boxIcon("devices", "teal")}
        <h2>${t("Join as a worker", "加入团队接单")}</h2>
        <p>${t("Drop an invitation file here or choose one below. You can check the hub before joining.", "将邀请文件拖到这里，或点击下方按钮选择。加入前可以核对总控。")}</p>
        ${pick()}
      </section>
    </div>
    <section class="card trial" role="status">
      ${running ? '<span class="spinner"></span>' : boxIcon(state.demo === "done" ? "verified" : "run", state.demo === "done" ? "green" : "muted")}
      <div><h2>${title}</h2><p>${detail}</p></div>
      ${maybe(!running, button(state.demo === "idle" ? t("Run demo", "运行演示") : t("Run again", "重新试跑"), "demo", "run"))}
    </section>`;
  if (running) for (const b of all(".routes .btn")) b.disabled = true;
  if (hub) $("#drop button").disabled = true;
}

function worker(state) {
  const modes = {
    idle: [
      t("Worker stopped", "已停止接单"),
      t("Resume to check for new work.", "恢复后自动检查新任务。"),
    ],
    connecting: [
      t("Connecting to the hub…", "正在连接总控…"),
      t("Checking the invitation and local tools.", "正在核对身份和本机工具。"),
    ],
    ready: [
      t("Ready for tasks", "在线，等待任务"),
      t(
        "This computer is connected. It will pick up compatible work automatically.",
        "已连接总控。新的匹配任务会自动在本机执行。",
      ),
    ],
    busy: [
      t("Working on a task", "正在处理任务"),
      t(
        "Results will return to the hub once the task finishes.",
        "任务完成后，结果将自动交回总控。",
      ),
    ],
    reconnecting: [
      t("Reconnecting…", "正在重新连接…"),
      t(
        "Check that the hub is running and reachable. This computer will keep trying.",
        "请检查总控是否开启、网络是否可达。本机会自动重试。",
      ),
    ],
    draining: [
      t("Finishing current work…", "正在完成手头的工作…"),
      t(
        "Keep the terminal open while the worker stops.",
        "请让终端保持打开，等待执行端安全停止。",
      ),
    ],
    failed: [
      t("Could not connect", "连接失败"),
      t(
        "Check local diagnostics. If the invitation was declined, request a new one.",
        "请查看本机诊断。若邀请被拒绝，请向总控申请新邀请。",
      ),
    ],
    external: [
      t("Already running", "已在运行"),
      t(
        "This computer is managed by another running instance. Stop it there.",
        "另一个已打开的程序负责本机接单。如需停止，请在原程序中操作。",
      ),
    ],
  };
  const [title, detail] = modes[state.state];
  const idle = ["idle", "failed"].includes(state.state);
  const pending = state.role === "pending" || state.role === "new";
  const canStop = !["external", "draining"].includes(state.state) && !idle;
  const label = t("Resume work", "恢复接单");
  main.innerHTML = `<section class="card station">
    ${boxIcon("devices", ["ready", "busy"].includes(state.state) ? "green" : "indigo")}
    <small>${t("This computer · Worker", "此电脑 · 执行端")}</small>
    <h1>${title}</h1>
    <p>${detail}</p>
    <div class="actions">
      ${maybe(idle && state.role !== "new", button(label, "resume", "run", "primary"))}
      ${maybe(idle && pending, pick())}
      ${maybe(canStop, button(t("Stop taking tasks", "停止接单"), "stop", "pause"))}
      ${button(t("Worker settings", "执行端设置"), "agents", "settings")}
    </div>
  </section>`;
}

function render(data) {
  const fresh = ["new", "hub"].includes(data.role) && data.state === "idle";
  if (JSON.stringify(data) === prev || done) return;
  prev = JSON.stringify(data);
  if (fresh) start(data);
  else worker(data);
  $("#dock").innerHTML =
    `<p>${icon("lock", 15)}<span>${t("Local launcher", "本机启动器")} · v${h(data.version)}<br>${t("Keep the terminal open while using Loomfleet.", "运行期间请保持终端窗口打开。")}</span></p>
   <div class="actions">${button(t("Diagnostics", "本机诊断"), "doctor", "pulse", "ghost small")}${maybe(fresh, button(t("Settings", "设置"), "agents", "settings", "ghost small"))}${button(t("Quit", "退出"), "quit", "", "ghost small")}</div>`;
}

function finish(title, detail) {
  done = true;
  clearTimeout(timer);
  main.innerHTML = `<section class="card station">${boxIcon("lock")}<h1>${h(title)}</h1><p>${h(detail)}</p></section>`;
  $("#dock").replaceChildren();
}
async function refresh() {
  clearTimeout(timer);
  const id = ++sequence;
  if (done) return;
  try {
    if (!hasSession()) throw new Error();
    const state = await api("state");
    if (id === sequence) render(state);
  } catch {
    if (id === sequence)
      finish(
        t("Launcher unavailable", "启动器不可用"),
        t(
          "Open Loomfleet again on this computer.",
          "请在此电脑上重新打开 Loomfleet。",
        ),
      );
  } finally {
    if (!done && id === sequence)
      timer = setTimeout(refresh, document.hidden ? 6000 : 1850);
  }
}
on("language", () => location.replace("/?" + (zh ? "en" : "zh")));
on("theme", () => {
  ctx.theme = theme() ? "light" : "dark";
  localStorage.setItem("theme", ctx.theme);
  header();
});
on("hub", async () => {
  const { panel } = await api("hub");
  done = true;
  clearTimeout(timer);
  sessionStorage.removeItem("hub-access");
  location.replace(panel.replace("/#", zh ? "/?zh#" : "/?en#"));
});
for (const op of ["demo", "stop", "resume"])
  on(op, async () => {
    await api(op);
    await refresh();
  });

on("quit", async () => {
  if (
    !(await confirmDialog(
      t("Quit Loomfleet?", "退出 Loomfleet？"),
      t(
        "This worker will finish current work and stop taking new tasks.",
        "本机将完成当前任务并停止接单。",
      ),
      t("Quit", "退出"),
    ))
  )
    return;
  await api("quit");
  sessionStorage.removeItem("hub-access");
  finish(
    t("You can close this tab", "可以关闭此标签页了"),
    t(
      "The launcher will close when current work finishes.",
      "当前任务完成后启动器会自行退出。",
    ),
  );
});

async function inspect(file) {
  if (!file) return;
  let invitation;
  try {
    if (file.size >= 65536) throw new Error();
    invitation = JSON.parse(await file.text());
  } catch {
    throw new Error(
      t(
        "Choose the original invitation JSON from the hub.",
        "请选择总控生成的原始 JSON 邀请文件。",
      ),
    );
  }
  const info = await api("inspect", { invitation });
  const endpoints = info.hosts
    .map(
      (host) =>
        `<code>${h(host.includes(":") ? "[" + host + "]" : host)}:${h(info.port)}</code>`,
    )
    .join("<br>");
  const el = dialog(
    t("Join this hub?", "确认加入此总控？"),
    `<div class="stack">
     <p>${t("Compare this code with the hub over a separate trusted channel.", "请通过另一个可信渠道，和总控核对识别码。")}</p>
     <div class="path-label">${icon("verified")}<span>${t("Hub code", "总控识别码")} · <code class="hub-code">${h(info.code)}</code></span></div>
     <div class="endpoints">${endpoints}</div>
     ${maybe(info.signal, `<div>${t("Signaling service", "信令服务")}<br><code>${h(info.signal)}</code></div>`)}
     ${maybe(info.expires, `<p>${t("Invitation expires", "邀请到期时间")} · ${timestamp(info.expires)}</p>`)}
     ${hint(t("Only join a hub you trust. It can run your enabled tools and send tasks to this computer.", "只加入可信总控。总控可向此电脑分派任务，调用本机已启用的工具。"), "warn")}
     </div>`,
    button(t("Cancel", "取消"), "close") +
      button(t("Trust and join", "信任并加入"), "join", "link", "primary"),
    "sheet",
    "narrow",
  );
  on("join", async () => {
    await api("join", { ref: info.ref });
    el.close();
    await refresh();
  });
}
on("choose", () => $("#invite").click());
$("#invite").onchange = (e) => {
  const [file] = e.target.files;
  e.target.value = "";
  guard(() => inspect(file));
};
document.addEventListener("dragover", (e) => {
  e.preventDefault();
  $("#drop")?.classList.add("over");
});
document.addEventListener("dragleave", (e) => {
  if (!e.relatedTarget) $("#drop")?.classList.remove("over");
});
document.addEventListener("drop", (e) => {
  e.preventDefault();
  const drop = $("#drop");
  drop?.classList.remove("over");
  if (drop && !drop.querySelector("button").disabled && !$("dialog[open]"))
    guard(() => inspect(e.dataTransfer.files[0]));
});

on("agents", async () => {
  const cfg = await api("agents");
  const options = [...new Set([...cfg.detected, ...cfg.allowed])];
  const el = dialog(
    t("Worker settings", "执行端设置"),
    `<form id="permissions" class="stack">
  ${field(t("Device name", "设备名称"), "worker-name", `<input id="worker-name" maxlength="80" placeholder="${t("System name", "系统名称")}" value="${h(cfg.name)}">`, t("This name is visible to the hub.", "该名称将显示在总控上。"))}
  ${field(t("File cache (MiB)", "文件缓存（MiB）"), "cache", `<input type="number" min="0" max="65536" id="cache" value="${h(cfg.cache_mib)}" required>`, t("Set 0 for temporary copies on new file tasks.", "设为 0 后，新文件任务只使用临时副本。"))}
  ${options.length ? `<fieldset><legend>${t("Allow model access", "允许模型调用")}</legend><div class="choices">${options.map((name) => `<label class="check"><input type="checkbox" name="allow" value="${h(name)}" ${cfg.allowed.includes(name) ? "checked" : ""}>${h(name)}</label>`).join("")}</div></fieldset>` : hint(t("No model adapters detected. Built-in tools remain available.", "未检测到模型适配器，仍可使用内置工具。"))}
  ${maybe(options.includes("ollama"), field(t("Installed Ollama model", "本机已安装的 Ollama 模型"), "model", `<input id="model" maxlength="160" value="${h(cfg.model)}">`))}
  ${maybe(options.length, hint(t("Model providers may receive selected data and charge your account. Only enable trusted adapters.", "模型服务商可能收到所选数据并产生费用。请只开启可信适配器。"), "warn"))}
  </form>`,
    button(t("Cancel", "取消"), "close") +
      submit(t("Save settings", "保存设置"), "permissions"),
  );
  bindForm("#permissions", async () => {
    const allow = all('#permissions [name="allow"]:checked').map(
      (x) => x.value,
    );
    if (
      allow.some((k) => !cfg.allowed.includes(k)) &&
      !(await confirmDialog(
        t("Enable model access?", "开启模型调用权限？"),
        t(
          "The hub can assign this computer tasks using your model account.",
          "总控可将使用你模型账号的任务分配给此电脑。",
        ),
        t("Enable", "开启"),
      ))
    )
      return;
    await api("save", {
      allow,
      name: $("#worker-name").value.trim() || undefined,
      cache_mib: Number($("#cache").value),
      model: $("#model")?.value.trim() || undefined,
    });
    el.close();
    notify(t("Settings saved.", "已保存设置。"));
  });
});
refresh();
