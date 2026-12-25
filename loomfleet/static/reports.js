import {
  $,
  api,
  boxIcon,
  button,
  bytes,
  chip,
  confirmDialog,
  ctx,
  dialog,
  download,
  fmt,
  goals,
  h,
  hint,
  icon,
  jobNames,
  maybe,
  modes,
  nodeName,
  notify,
  on,
  option,
  recipe,
  t,
  timestamp,
} from "./common.js";
import { queueLine, queueTime, taskError } from "./queue.js";
const stat = (label, value, tone = "") =>
  `<div class="${tone}"><span>${h(label)}</span><b>${h(value)}</b></div>`;
const sectionTitle = (label) => `<h3>${h(label)}</h3>`;
const first = (xs) =>
  Array.isArray(xs) && xs.length
    ? xs.slice(0, 8).map(String).join(", ") + (xs.length > 8 ? " …" : "")
    : "—";
function table(columns, rows, label = t("Results table", "结果表格")) {
  const output = rows
    .slice(0, 120)
    .map(
      (row) => `<tr>${row.map((cell) => `<td>${h(cell)}</td>`).join("")}</tr>`,
    )
    .join("");
  return `<div class="report-table" tabindex="0" role="region" aria-label="${h(label)}"><table><thead><tr>${columns.map((c) => `<th scope="col">${h(c)}</th>`).join("")}</tr></thead><tbody>${output}</tbody></table></div>${maybe(rows.length > 120, `<small>${t("Showing 120 rows. Export for the complete report.", "仅显示前 120 条，导出文件可查看全部。")}</small>`)}`;
}
function tableAudit(name, stats) {
  const caption = `<h4>${h(name)}</h4>`;
  const label = t("Table check", "表格质检") + " · " + name;
  if (!stats.data) {
    const columns = [
      t("Sheet", "工作表"),
      t("Stored rows", "存储行"),
      t("Populated cells", "非空单元格"),
      t("Formula cells", "公式单元格"),
    ];
    return (
      caption +
      table(
        columns,
        Object.entries(stats).map(([sheet, s]) => [
          sheet,
          fmt(s.stored_rows),
          fmt(s.populated_cells),
          fmt(s.formula_cells),
        ]),
        label,
      )
    );
  }
  const x = stats.data;
  const empty = x.empty_by_column.reduce((a, b) => a + Number(b), 0);
  const issues =
    x.width_mismatch_count ?? x.width_mismatch_lines_first_100.length;
  const columns = [
    t("Column", "列名"),
    t("Empty cells", "缺值数"),
    t("Sample lines", "示例行号"),
  ];
  const rows = x.empty_by_column.map((n, i) => [
    x.headers?.[i] || t("Column ", "第 ") + (i + 1) + t("", " 列"),
    fmt(n),
    first(x.empty_sample_lines?.[i]),
  ]);
  return `${caption}<div class="stats">${stat(t("Data rows", "数据行"), fmt(x.rows))}${stat(t("Empty cells", "缺失单元格"), fmt(empty), empty ? "issue" : "")}${stat(t("Uneven rows", "行宽异常"), fmt(issues), issues ? "issue" : "")}</div>
 ${issues ? hint(t("Rows with a different column count · lines ", "与表头列数不一致的行号 ") + first(x.width_mismatch_lines_first_100), "warn") : ""}
 ${x.duplicates?.length ? hint(t("Duplicate column names — ", "重复列名 ") + first(x.duplicates), "warn") : ""}
 ${x.blank_headers?.length ? hint(t("Blank column names at ", "缺少列名的位置 ") + first(x.blank_headers), "warn") : ""}
 ${table(columns, rows, label)}<small>${t("Line numbers include the header. Quoted multiline rows use their final line.", "行号包含表头。跨行记录使用最后一行的行号。")}</small>`;
}
function structured(name, data) {
  const entries = Object.entries(data);
  if (!entries.length) {
    return hint(
      name === "duplicates"
        ? t("No identical files found.", "未发现内容完全相同的文件。")
        : t("No items found.", "没有发现匹配项。"),
    );
  }
  const file = t("File", "文件");
  const lines = t("Lines", "行数");
  switch (name) {
    case "lookup": {
      const rows = data.preview.map((v) => [
        fmt(v.line),
        v.value + (v.shortened ? "…" : ""),
      ]);
      const value = data.equals || t("(empty)", "（空值）");
      const widthWarning = t(
        ` ${data.uneven_rows === 1 ? "row differs" : "rows differ"} from the header width. Missing trailing cells count as empty.`,
        " 行与表头列数不一致，末尾缺列按空值处理。",
      );
      return `<h4>${h(data.file)} · ${h(data.filter_column)} = ${h(value)}</h4>
        <div class="stats">${stat(t("Rows", "数据行"), fmt(data.rows))}${stat(t("Matched", "匹配行"), fmt(data.matches))}
        ${data.sum != null ? stat(t("Sum", "合计"), String(data.sum)) : stat(t("Uneven rows", "异常行宽"), fmt(data.uneven_rows))}</div>
        ${data.uneven_rows ? hint(fmt(data.uneven_rows) + widthWarning, "warn") : ""}
        ${rows.length ? table([t("Source line", "原始行号"), data.result_column], rows) : hint(t("No matching rows.", "没有匹配记录。"))}
        <small>${t("Showing up to 100 matches. Choose matches.jsonl above for the complete results. Multiline records use their final line.", "此处最多显示 100 条。上方选择 matches.jsonl 可导出完整明细，跨行记录标记最后一行。")}</small>`;
    }
    case "table-audit":
      return (
        entries
          .slice(0, 10)
          .map(([p, s]) => tableAudit(p, s))
          .join("") +
        maybe(
          entries.length > 10,
          hint(
            t(
              "Showing ten files. Export all results below.",
              "仅展示前十个文件，完整结果可导出。",
            ),
          ),
        )
      );
    case "inventory":
      return table(
        [file, t("Size", "大小"), "SHA-256"],
        entries.map(([p, a]) => [p, bytes(a[0]), a[1]]),
      );
    case "editorial":
      return table(
        [
          file,
          lines,
          t("Characters", "字符数"),
          t("Long lines", "长行行号"),
          t("Repeated lines", "重复行号"),
          t("Placeholders", "待办行号"),
        ],
        entries.map(([p, s]) => [
          p,
          fmt(s.lines),
          fmt(s.characters),
          first(s.long_lines),
          first(s.repeated),
          first(s.placeholders),
        ]),
      );
    case "duplicates":
      return table(
        [t("Matching files", "相同文件"), t("Copies", "份数")],
        entries.map(([, a]) => [first(a), fmt(a.length)]),
      );
    case "sources":
      return table(
        [t("Reference", "引用"), file],
        entries.map(([ref, a]) => [ref, first(a)]),
      );
    case "locales":
      return table(
        [file, t("Missing keys", "缺失翻译键"), t("Count", "数量")],
        entries.map(([p, a]) => [p, first(a), fmt(a.length)]),
      );
    case "syntax":
      return table(
        [file, t("Result", "结果")],
        entries.map(([p, result]) => [
          p,
          result === "parsed"
            ? t("Parsed", "解析通过")
            : t("Skipped", "已跳过"),
        ]),
      );
    default:
      return "";
  }
}
function preview(item) {
  let content = "";
  if (item.kind === "text") {
    let formatted = "";
    if (item.path === item.recipe + ".json") {
      try {
        formatted = structured(item.recipe, JSON.parse(item.text));
      } catch {
        formatted = "";
      }
    }
    const raw = `<pre class="raw" tabindex="0">${h(item.text)}</pre>`;
    content = formatted
      ? formatted +
        `<details><summary>${t("View raw JSON", "查看原始 JSON")}</summary>${raw}</details>`
      : raw;
  } else {
    content = hint(
      item.kind === "large"
        ? t(
            "Preview limit is 256 KiB. Use the results folder to view this file.",
            "预览上限为 256 KiB，请打开交付目录查看。",
          )
        : t(
            "Binary files are available in the local results folder.",
            "二进制文件可在本机交付目录中查看。",
          ),
    );
  }
  return `<div class="report-content">${content}<div class="between"><small>${h(bytes(item.bytes))}</small>
 ${maybe(item.downloadable, button(t("Save file", "另存文件"), "download-output", "download", "small", item.path))}</div></div>`;
}
async function loadPreview(id, path) {
  const el = $("#preview");
  if (!el) return;
  el.setAttribute("aria-busy", "true");
  el.dataset.path = path;
  try {
    const item = await api("preview", { id, path });
    if (el.isConnected && ctx.run === id && el.dataset.path === path)
      el.innerHTML = preview(item);
  } catch (error) {
    if (el.isConnected) el.innerHTML = hint(error.message, "warn");
  } finally {
    el.setAttribute("aria-busy", "false");
  }
}
function timeline(r) {
  if (!r.jobs.length) return "";
  return `<details class="timeline" ${r.status === "working" || r.status === "failed" ? "open" : ""}><summary>${t("Steps", "执行步骤")} · ${r.jobs.filter((j) => j.status === "done").length}/${r.jobs.length}</summary>
 <ol>${r.jobs
   .map((job) => {
     const label = [
       jobNames[job.kind] || job.kind,
       job.used,
       job.node && !job.reason ? nodeName(job.node) : "",
     ]
       .filter(Boolean)
       .join(" · ");
     const note = queueLine(job) || taskError(job.error);
     return `<li><div class="between"><b>${h(label)}</b>${chip(job)}</div>
 ${maybe(note, `<p>${h(note)}</p>`)}
 ${job.reason ? `<small>${h(queueTime(job))}</small>` : ""}
 ${maybe(job.attempt > 1, `<small>${t("Attempt ", "第 ")}${job.attempt}${t("", " 次尝试")}</small>`)}</li>`;
   })
   .join("")}</ol></details>`;
}
function checks(r) {
  if (!["single", "team", "report"].includes(r.mode)) return "";
  const evidence = r.evidence || {};
  const source = evidence.source;
  const rows = [];
  if (source)
    rows.push([
      t("Quotation found in", "原文位置"),
      source.path +
        " · " +
        t("line ", "第 ") +
        source.line +
        (source.line !== source.end_line ? "–" + source.end_line : "") +
        t("", " 行"),
    ]);
  if (evidence.outputs)
    rows.push([
      t("Exact output list", "交付文件清单"),
      r.expected_files.join(", "),
    ]);
  if (evidence.phrases)
    rows.push([
      t("Required phrases found", "已匹配短语"),
      fmt(evidence.phrases),
    ]);
  if (
    r.verify &&
    r.jobs?.some((j) => j.kind === "recipe" && j.status === "done") &&
    ["ready", "done"].includes(r.status)
  )
    rows.push([t("Tool completed", "完成工具检查"), recipe(r.verify)]);
  const review = r.review;
  if (!rows.length && !review) return "";
  const tableContent = rows.length
    ? table(
        [t("Check", "检查项"), t("Result", "结果")],
        rows,
        t("Verification", "验收依据"),
      )
    : "";
  return (
    "<section>" +
    sectionTitle(t("Verification", "验收依据")) +
    tableContent +
    (review
      ? "<h4>" +
        t("Model review", "模型复核") +
        '</h4><p class="prose">' +
        h(review) +
        "</p>"
      : "") +
    "<small>" +
    t(
      "A model review or an exact quotation cannot establish factual accuracy.",
      "模型复核和原文匹配都无法保证结论正确。",
    ) +
    "</small></section>"
  );
}
function reportBody(r) {
  const kind = r.mode === "recipe" ? recipe(r.recipe) : modes[r.mode];
  const showOutput =
    ["ready", "done"].includes(r.status) && r.artifacts?.length;
  const showSummary =
    r.mode !== "recipe" &&
    r.mode !== "probe" &&
    r.summary &&
    (r.mode === "report" || r.summary !== r.review);
  const summary =
    r.mode === "probe" && r.status === "done"
      ? t("Workers verified the same data — ", "已完成相同内容校验的设备数 ") +
        r.parts.length
      : showSummary
        ? r.summary
        : "";
  const files = r.files || [];
  const details = r.parts?.filter((p) => p.summary && r.mode !== "probe") || [];
  return `<div class="run-summary">
 <div class="between">${chip(r)}<code>${h(r.id)}</code></div>
 <h3>${h(goals(r))}</h3><p>${h([kind, timestamp(r.created), fmt(files.length) + t(files.length === 1 ? " file" : " files", " 个文件")].join(" · "))}</p>
 </div>${maybe(r.phone, hint(t("Sent from phone · ", "手机派发 · ") + r.phone))}${maybe(r.error, hint(taskError(r.error), "warn"))}
 ${maybe(r.status === "ready", hint(t("Review the diff before writing to your project.", "请先查看差异，确认后才会写入项目。")))}
 ${maybe(r.autonomous && r.status === "working", hint(t("Agents will apply approved changes after all required checks pass.", "AI 自主交付已开启。复核和必要检查通过后会自动合并。")))}
 ${maybe(r.autonomous && r.merged && !r.reverted, hint(t("Reviewed and applied automatically. You can undo this delivery.", "Agent 已复核并自动合并。需要时可撤销写入。")))}
 ${maybe(r.already_applied, hint(t("The same content was already present. No files were changed.", "文件内容已一致，无需重复写入。")))}
 ${maybe(summary, `<section><h3>${t("Summary", "结论")}</h3><p class="prose">${h(summary)}</p></section>`)}
 ${
   showOutput
     ? `<section class="report"><div class="between">${sectionTitle(t("Results", "交付结果"))}
 ${r.artifacts.length > 1 ? `<select id="output" aria-label="${t("Result file", "结果文件")}">${r.artifacts.map((f) => option(f, f)).join("")}</select>` : tagOutput(r.artifacts[0])}
 </div><div id="preview"></div></section>`
     : ""
 }
 ${maybe(r.mode === "recipe" && !showOutput && r.summary, `<p class="prose">${h(r.summary)}</p>`)}
 ${maybe(details.length, `<details><summary>${t("Worker notes", "设备交接说明")}</summary>${details.map((part) => `<h4>${h(nodeName(part.node))}</h4><p class="prose">${h(part.summary)}</p>`).join("")}</details>`)}
 ${checks(r)}
 ${timeline(r)}
 ${maybe(files.length, `<details><summary>${t("Inputs", "输入文件")} · ${files.length}</summary><pre class="raw">${h(files.join("\n"))}</pre></details>`)}
 <div id="delta"></div>`;
}
function tagOutput(path) {
  return `<span class="tag">${h(path)}</span>`;
}
function controls(r) {
  const b = (label, key, ico, kind = "") => button(label, key, ico, kind, r.id);
  const ready = r.status === "ready";
  const finished = r.status === "done";
  const stuck = r.status === "merging" && r.error;
  return [
    maybe(
      r.status === "working",
      r.held
        ? b(t("Resume task", "恢复任务"), "resume-task", "run", "primary")
        : b(t("Pause task", "暂停任务"), "pause-task", "pause"),
    ),
    maybe(
      ["working", "ready"].includes(r.status),
      b(t("Cancel task", "取消任务"), "cancel", "x", "text-danger"),
    ),
    maybe(
      ready || r.merged || stuck,
      b(t("View diff", "查看差异"), "diff", "code"),
    ),
    maybe(finished || ready, b(t("Show files", "交付目录"), "show", "folder")),
    maybe(
      finished && r.merged && !r.reverted,
      b(t("Undo", "撤销写入"), "undo", "undo"),
    ),
    maybe(
      ready || (stuck && r.direction !== "undo"),
      b(t("Apply changes", "写入项目"), "merge", "check", "primary"),
    ),
    maybe(
      stuck && r.direction === "undo",
      b(t("Continue undo", "继续撤销"), "undo", "undo"),
    ),
    maybe(
      !["merging", "working", "ready"].includes(r.status) &&
        r.mode !== "proposal",
      b(t("Run again", "再运行一次"), "again", "refresh", "primary"),
    ),
  ].join("");
}

let version = "";
let request = 0;
export async function detail(id) {
  ctx.run = id;
  version = "";
  dialog(
    t("Task details", "任务详情"),
    `<div class="loading"><span class="spinner"></span></div>`,
  );
  await refreshDetail(true);
}
export async function refreshDetail(force = false) {
  const id = ctx.run;
  if (!id || !$("#sheet").open) return;
  if (!force && version === "finished") return;
  const q = ++request;
  let r;
  try {
    r = await api("inspect", { id });
  } catch (error) {
    if (ctx.run === id && $("#sheet").open)
      $("#sheet .dialog-body").innerHTML = hint(error.message, "warn");
    return;
  }
  if (ctx.run !== id || !$("#sheet").open || q !== request) return;
  const stamp = JSON.stringify([
    r.status,
    r.held,
    r.error,
    r.jobs.map((j) => [
      j.status,
      j.reason,
      j.worker,
      j.deadline,
      j.node,
      j.attempt,
    ]),
  ]);
  if (!force && version === stamp) return;
  version = ["done", "failed", "cancelled"].includes(r.status)
    ? "finished"
    : stamp;
  const current = $("#sheet .dialog-body").scrollTop;
  dialog(t("Task details", "任务详情"), reportBody(r), controls(r));
  $("#sheet .dialog-body").scrollTop = current;
  if ($("#output"))
    $("#output").onchange = (e) => loadPreview(r.id, e.target.value);
  if ($("#preview")) await loadPreview(r.id, r.artifacts[0]);
}
on("download-output", async (path) => {
  const blob = await api("export", { id: ctx.run, path });
  download(path.split("/").at(-1), blob);
});
on("show", (id) => api("show", { id }));
on("diff", async (id) => {
  const { diff } = await api("diff", { id });
  if (!$("#delta")) return;
  $("#delta").innerHTML =
    sectionTitle(t("Proposed changes", "修改差异")) +
    `<pre class="raw diff" tabindex="0">${diff
      .split("\n")
      .map(
        (s) =>
          `<span class="${s.startsWith("+") ? "added" : s.startsWith("-") ? "removed" : ""}">${h(s)}</span>`,
      )
      .join("\n")}</pre>`;
  $("#delta").scrollIntoView({ block: "nearest" });
  $("#delta pre").focus({ preventScroll: true });
});
on("again", async (id) => {
  const { id: next } = await api("again", { id });
  await detail(next);
  await ctx.refresh();
});
for (const [key, held] of [
  ["resume-task", false],
  ["pause-task", true],
]) {
  on(key, async (id) => {
    if (
      held &&
      !(await confirmDialog(
        t("Pause this task?", "暂停此任务？"),
        t(
          "Only future assignments will wait. Running steps and queue deadlines continue.",
          "后续步骤将暂停派发。正在执行的步骤会继续，排队期限保持不变。",
        ),
        t("Pause task", "暂停任务"),
      ))
    )
      return;
    await api("hold", { id, held });
    await refreshDetail(true);
    await ctx.refresh();
  });
}
const choices = {
  cancel: [
    t("Cancel this task?", "取消此任务？"),
    t(
      "Workers will be asked to stop. Dispatched model calls may still incur charges.",
      "会通知执行设备停止任务，已发出的模型请求仍可能计费。",
    ),
    t("Cancel task", "确认取消"),
  ],
  merge: [
    t("Apply these changes?", "写入这些修改？"),
    t(
      "The controller checks for conflicts before changing project files.",
      "写入项目文件前，总控会检查版本冲突。",
    ),
    t("Apply changes", "确认写入"),
  ],
  undo: [
    t("Undo this delivery?", "撤销这次写入？"),
    t(
      "Restore the previous contents and remove files created by this delivery. Later edits will block the operation.",
      "将恢复原内容并移除此交付新建的文件。存在后续修改时会停止操作。",
    ),
    t("Undo delivery", "确认撤销"),
  ],
};
for (const [key, prompt] of Object.entries(choices)) {
  on(key, async (id) => {
    if (!(await confirmDialog(...prompt, key !== "merge"))) return;
    await api(key, { id, confirm: true });
    await refreshDetail(true);
    await ctx.refresh();
    notify(t("Task updated.", "任务已更新。"));
  });
}
