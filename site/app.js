"use strict";
const workerURL = new URL("worker.js", document.currentScript.src);
const q = (s) => document.querySelector(s);
const zh = document.documentElement.lang.startsWith("zh");
const text = (en, cn) => (zh ? cn : en);
const answer = q("#answer"),
  run = q("#run"),
  reset = q("#reset"),
  local = q("#local");
const initial = answer.textContent;
const jobs = Array.from(document.querySelectorAll(".jobs li"));
const names = jobs.map((el) => el.querySelector("small").textContent);
let stage = 0;
let busy = false;
function paint(sample) {
  const rows = sample.text.trimEnd().split("\n").slice(1);
  q("#rows").replaceChildren(
    ...rows.map((line) => {
      const row = document.createElement("tr");
      const data = line.split(",");
      for (let column = 0; column < 4; column++) {
        const cell = document.createElement(column === 0 ? "th" : "td");
        if (column === 0) cell.scope = "row";
        cell.textContent = data[column] || "—";
        if (!data[column])
          cell.setAttribute("aria-label", text("Empty", "空白"));
        row.append(cell);
      }
      return row;
    }),
  );
}
function execute(job, sample) {
  return new Promise((resolve, reject) => {
    const instance = new Worker(workerURL);
    const stop = (reason) => {
      instance.terminate();
      clearTimeout(timer);
      if (reason) reject(new Error("Check unavailable"));
    };
    const timer = setTimeout(() => stop(true), 9500);
    instance.onmessage = ({ data }) => {
      stop(!data.ok);
      if (data.ok) resolve(data.result);
    };
    instance.onerror = () => stop(true);
    instance.postMessage({ job, sample });
  });
}
function showJob(i, kind, content) {
  const el = jobs[i];
  el.className = kind;
  el.querySelector("small").textContent = content;
}
function mark(item, col) {
  const cell = q("#rows").rows[item.line - 2].cells[col];
  cell.removeAttribute("aria-label");
  cell.className = "error";
  cell.textContent =
    col === 2 ? text("Empty", "空值") : text("Missing", "缺列");
}
function restart() {
  if (busy) return;
  stage = 0;
  paint(samples[0]);
  jobs.forEach((el, i) => showJob(i, "", names[i]));
  answer.textContent = initial;
  answer.className = "";
  q("#run span").textContent = text("Run checks", "运行检查");
  reset.hidden = true;
  local.hidden = false;
  q("#next-pair").hidden = true;
}
async function launch() {
  if (busy) return;
  if (stage === 2) restart();
  const current = samples[stage];
  const corrected = stage === 1;
  busy = true;
  run.setAttribute("aria-disabled", "true");
  reset.disabled = true;
  paint(current);
  answer.textContent = text("Checking sample data…", "正在检查示例数据…");
  q("#run span").textContent = text("Checking…", "检查中…");
  jobs.forEach((el, i) => showJob(i, "busy", text("Working…", "处理中…")));
  try {
    const [missing, uneven, verified] = await Promise.all(
      jobs.map((el, i) => execute(i, current)),
    );
    if (!verified) throw new Error();
    const messages = [];
    for (const [i, items] of [missing, uneven].entries()) {
      const v = items[0];
      showJob(
        i,
        v ? "problem" : "good",
        v ? text(`Line ${v.line}`, `第 ${v.line} 行`) : text("Passed", "通过"),
      );
      if (v) {
        mark(v, i + 2);
        messages.push(
          i === 0
            ? text(`${v.order} has no quantity`, `${v.order} 数量为空`)
            : text(`${v.order} has no region`, `${v.order} 缺少地区`),
        );
      }
    }
    showJob(2, "good", text("SHA-256 OK", "摘要一致"));
    answer.className = messages.length ? "found" : "passed";
    answer.textContent = messages.length
      ? messages.join(zh ? "，" : ". ") + (zh ? "。" : ".")
      : text(
          "All checks passed. The example now includes both missing values.",
          "检查通过。示例已补上数量和地区。",
        );
    stage = corrected ? 2 : 1;
    q("#run span").textContent = corrected
      ? text("Run original again", "再查原表")
      : text("Try corrected data", "检查修正后的示例");
    local.hidden = true;
    q("#next-pair").hidden = !corrected;
    reset.hidden = false;
  } catch {
    answer.className = "found";
    answer.textContent = text(
      "The browser could not finish the check. Try the desktop command below.",
      "浏览器未能完成检查，请尝试下方的电脑命令。",
    );
    jobs.forEach((el, i) => showJob(i, "", names[i]));
    q("#run span").textContent = text("Retry", "重试");
  } finally {
    busy = false;
    run.removeAttribute("aria-disabled");
    reset.disabled = false;
  }
}
reset.addEventListener("click", () => {
  restart();
  run.focus();
});
run.addEventListener("click", launch);
q('a[href="#lab"]').addEventListener("click", () => {
  if (stage === 0 && !busy) launch();
});
restart();
run.disabled = false;

// Leave every command readable when JavaScript is unavailable.
const runtime = q("#runtime");
const snippets = Array.from(document.querySelectorAll(".snippet"));
const copyLabel = q("#copy span").textContent;
let commandRevision = 0;
function selectRuntime() {
  commandRevision++;
  for (const [index, snippet] of snippets.entries()) {
    snippet.querySelector("h3").hidden = true;
    snippet.hidden = index !== runtime.selectedIndex;
  }
  q("#clip").textContent = "";
  q("#copy span").textContent = copyLabel;
}
runtime.addEventListener("change", selectRuntime);
window.addEventListener("pageshow", selectRuntime);
selectRuntime();
q("#command-tools").hidden = false;
q("#copy").onclick = async () => {
  const command = snippets[runtime.selectedIndex].querySelector("code");
  const revision = ++commandRevision;
  try {
    await navigator.clipboard.writeText(command.textContent);
    if (revision !== commandRevision) return;
    q("#clip").textContent = text(
      "Copied the command for " + runtime.value + ".",
      "已复制 " + runtime.value + " 命令。",
    );
    q("#copy span").textContent = text("Copied", "已复制");
  } catch {
    if (revision !== commandRevision) return;
    q("#copy span").textContent = copyLabel;
    const selection = window.getSelection(),
      range = document.createRange();
    range.selectNodeContents(command);
    selection.removeAllRanges();
    selection.addRange(range);
    q("#clip").textContent = text(
      "Command selected. Copy it with your device’s Copy action.",
      "命令已选中，请使用设备的复制功能。",
    );
  }
};
