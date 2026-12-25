// The hub owns the rules. All edits remain local until the operator confirms.
import {
  $,
  api,
  bindForm,
  button,
  bytes,
  confirmDialog,
  ctx,
  dialog,
  fmt,
  h,
  hint,
  notify,
  on,
  submit,
  t,
} from "./common.js";

const groups = [
  [
    t("Access", "授权"),
    {
      grant_hours: t(
        "Maximum MCP grant duration (hours)",
        "MCP 授权最长时长（小时）",
      ),
      phone_hours: t(
        "Maximum temporary phone session (hours)",
        "临时手机授权最长时长（小时）",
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

const keys = Object.keys(names);
const zeroPolicy = {
  grant_hours: t(
    "Can grant access until revoked",
    "可单独选择永久授权，直至撤销",
  ),
  phone_hours: t("Can approve access until disconnect", "可单独选择授权至断开"),
  queue_seconds: t("No queue deadline", "不设排队时限"),
  parallel: t(
    "One step per worker, no hub limit",
    "总控不限并发，每台设备同时执行一步",
  ),
  phones: t(
    "No HTTPS session limit. One direct phone at a time.",
    "HTTPS 手机数量不限。直连同时只接一部。",
  ),
  workers: t("No enrollment limit", "不限接入设备数"),
  catalog: t("Show the entire eligible list", "显示全部可选文件"),
  search_chars: t("Return the whole matching line", "返回完整的匹配行"),
};

// Break down time without rounding away a one-second queue policy.
function duration(seconds) {
  const parts = [];
  for (const [size, unit] of [
    [86400, t("d", "天")],
    [3600, t("h", "小时")],
    [60, t("min", "分钟")],
    [1, t("s", "秒")],
  ]) {
    const amount = Math.floor(seconds / size);
    if (amount) parts.push(`${fmt(amount)} ${unit}`);
    seconds %= size;
  }
  return parts.join(" ");
}

function amount(key, value) {
  if (!value) return zeroPolicy[key] || t("No policy limit", "不设业务上限");
  if (key === "queue_seconds") return duration(value);
  if (key.endsWith("_hours")) return duration(value * 3600);
  if (key.endsWith("_bytes")) {
    const bin =
      value >= 2 ** 30
        ? 2 ** 30
        : value >= 2 ** 20
          ? 2 ** 20
          : value >= 1024
            ? 1024
            : 1;
    return ((10 * value) % bin ? "≈ " : "") + bytes(value);
  }
  return "";
}

function explain(key, values) {
  const value = values[key];
  const parts = [amount(key, value)];
  if (
    key === "file_bytes" &&
    values.total_bytes &&
    (!value || value > values.total_bytes)
  ) {
    parts.push(
      t("The smaller total limit still applies", "仍受更小的总量上限约束"),
    );
  }
  if (key === "total_bytes" && (!value || value > 16 * 1024 * 1024)) {
    parts.push(
      t("Snapshots still have a 16 MiB ceiling", "文本快照仍有 16 MiB 保护"),
    );
  }
  if (key === "proposal_bytes" && (!value || value >= 4 * 1024 * 1024)) {
    parts.push(
      t("The full request must fit within 4 MiB", "完整请求仍须在 4 MiB 以内"),
    );
  }
  if (key === "queue_seconds") parts.push(t("For new tasks", "仅对新任务生效"));
  return parts.filter(Boolean).join(" · ");
}

function limitField(key, label, value) {
  const min = key === "invite_hours" ? 1 : 0;
  const max = key.endsWith("_hours") ? 50000000 : 2147483647;
  const id = "limit-" + key;
  return `<div class="limit-row">
    <div><label for="${id}">${h(label)}</label><small id="${id}-note"></small></div>
    <input id="${id}" type="number" aria-describedby="${id}-note" inputmode="numeric" step="1" required min="${min}" max="${max}" value="${h(value)}">
  </div>`;
}

function editor(previous) {
  const links = groups.map(
    ([title], i) =>
      `<button data-limit-group="${i}" type="button">${h(title)}</button>`,
  );
  const blocks = groups.map(
    ([title, fields], i) => `<fieldset id="limit-group-${i}" tabindex="-1">
      <legend>${h(title)}</legend>
      ${Object.entries(fields)
        .map(([k, label]) => limitField(k, label, previous[k]))
        .join("")}
    </fieldset>`,
  );
  return `<form id="limits-form" class="form">
    ${hint(
      t(
        "Use 0 to remove a policy limit except for invitations. Open-ended access still requires separate approval. Existing grants are never extended automatically.",
        "除一次性邀请外，填 0 可取消相应业务上限。永久授权和授权至断开仍需在每次授权时单独确认，已有授权不会自动延期。",
      ),
    )}
    <div class="limit-nav" role="group" aria-label="${t("Jump to a section", "跳至设置分组")}">${links.join("")}</div>
    ${blocks.join("")}
    <p class="subtext">${t(
      "These limits apply to the whole hub. File protections, transport safeguards, provider limits and one step per worker still apply. Lowering device limits does not remove existing devices.",
      "设置对整个总控生效。仍保留文件保护、传输保护、模型服务商限制和每台设备同时执行一步的规则。调低设备上限不会移除已接入的设备。",
    )}</p>
  </form>`;
}

on("edit-limits", async () => {
  const [previous, defaults] = await Promise.all([
    api("limits"),
    api("limits", { defaults: true }),
  ]);
  dialog(
    t("Permissions & limits", "权限与限制"),
    editor(previous),
    button(t("Reset form", "恢复默认值"), "reset-limits") +
      button(t("Cancel", "取消"), "close") +
      submit(t("Save", "保存"), "limits-form"),
    "sheet",
    "limit-dialog",
  );
  const form = $("#limits-form");
  const controls = Object.fromEntries(keys.map((k) => [k, $("#limit-" + k)]));
  const read = () =>
    Object.fromEntries(keys.map((k) => [k, controls[k].valueAsNumber]));
  function describe() {
    const values = read();
    for (const key of keys) {
      const input = controls[key];
      const changed = values[key] !== previous[key];
      const note = $("#" + input.id + "-note");
      const details = input.validity.valid
        ? explain(key, values)
        : t(
            `Enter a whole number from ${fmt(input.min)} to ${fmt(input.max)}`,
            `请输入 ${fmt(input.min)} 至 ${fmt(input.max)} 的整数`,
          );
      const original = changed ? t("Saved ", "原值 ") + fmt(previous[key]) : "";
      const fallback =
        !details && !changed ? t("Default ", "默认 ") + fmt(defaults[key]) : "";
      const text = [details, original, fallback].filter(Boolean).join(" · ");
      if (note.textContent !== text) note.textContent = text;
      input.closest(".limit-row").classList.toggle("changed", changed);
    }
  }
  form.addEventListener("input", describe);
  describe();
  for (const link of form.querySelectorAll("[data-limit-group]")) {
    link.onclick = () => {
      const group = $("#limit-group-" + link.dataset.limitGroup);
      group.focus({ preventScroll: true });
      group.scrollIntoView({ block: "start" });
    };
  }
  on("reset-limits", () => {
    for (const k of keys) controls[k].value = defaults[k];
    describe();
    notify(
      t("Review the defaults and save to apply.", "已填入默认值，保存后生效。"),
    );
  });
  bindForm("#limits-form", async () => {
    const draft = read();
    const changed = keys.filter((k) => draft[k] !== previous[k]);
    if (!changed.length) {
      $("#sheet").close();
      return;
    }
    const changes = changed.map((k) => ({
      label: names[k],
      before: fmt(previous[k]),
      after: fmt(draft[k]),
      detail: explain(k, draft),
    }));
    if (
      !(await confirmDialog(
        t("Apply hub limits?", "确认调整总控限制？"),
        changes,
        t("Apply", "应用"),
      )) ||
      !form.isConnected
    )
      return;
    const values = Object.fromEntries(changed.map((k) => [k, draft[k]]));
    try {
      const saved = await api("limits", { values, previous });
      if (!form.isConnected || !ctx.board) return;
      ctx.board.limits = saved;
    } catch (error) {
      if (
        error.message === "Limits changed in another tab. Reopen and try again."
      ) {
        throw new Error(
          t(
            "Another window changed these limits. Nothing was saved here. Reopen the form to see the latest values.",
            "其他窗口已更新限制。本次修改未保存，请重新打开表单核对最新值。",
          ),
        );
      }
      throw error;
    }
    $("#sheet").close();
    await ctx.refresh();
    notify(t("Limits saved.", "限制已保存。"));
  });
});
