import {
  $,
  api,
  button,
  confirmDialog,
  ctx,
  dialog,
  download,
  field,
  fmt,
  h,
  hint,
  icon,
  notify,
  on,
  t,
  timestamp,
} from "./common.js";

const countHelp = t("Up to 64 per download", "每次最多生成 64 份");
const manage = () =>
  button(
    t("Manage invitations", "管理邀请"),
    "pending-invites",
    "layers",
    "small",
  );
function controls() {
  return `<div class="invite-sizing">
    <div><label for="invite-count">${t("Computers to invite", "邀请几台电脑")}</label><small id="count-hint">${countHelp}</small></div>
    <div class="stepper">
      <button type="button" id="fewer" aria-label="${t("One fewer computer", "减少一台")}">−</button>
      <input type="number" id="invite-count" inputmode="numeric" min="1" max="64" step="1" required value="1" aria-describedby="count-hint">
      <button type="button" id="more" aria-label="${t("One more computer", "增加一台")}">+</button>
    </div>
  </div>`;
}

on("invite", async () => {
  const b = ctx.board;
  const candidates = await api("addresses").catch(() => null);
  const addr = candidates
    ? candidates.hosts.join(" · ")
    : b.endpoint || t("Choose an address in settings", "请先在设置中选择地址");
  const el = dialog(
    t("Invite workers", "邀请执行设备"),
    `${controls()}
    <ol class="steps">
      <li id="handoff"></li>
      <li>${t("On each worker, choose Join and open its JSON file. Check the expiry in Invitations. Each file works once.", "在每台执行端选择「加入」，打开各自的 JSON。邀请仅可使用一次，有效期见邀请列表。")}</li>
      <li>${t("Compare the hub code over a separate trusted channel before confirming.", "通过另一个可信渠道核对总控识别码，确认后保持程序运行。")}</li>
    </ol>
    <div class="path-label">${icon("link")}<span>${h(addr)} · TLS ${b.port}</span></div>
    ${candidates?.code ? `<div class="path-label">${icon("verified")}<span>${t("Hub code", "总控识别码")} · <code class="hub-code">${h(candidates.code)}</code></span></div>` : ""}
    <div id="invite-safety" aria-live="polite"></div>
    <div id="invite-manage" class="between wrap" ${b.invitation_count ? "" : "hidden"}><small></small>${manage()}</div>`,
    button(
      t("Address settings", "地址设置"),
      "nav",
      "settings",
      "",
      "settings",
    ) +
      button(
        t("Download invitation", "下载邀请文件"),
        "download-invite",
        "download",
        "primary",
      ),
    "sheet",
    "narrow",
  );
  const input = $("#invite-count"),
    minus = $("#fewer"),
    plus = $("#more");
  const save = el.querySelector('[data-do="download-invite"]');
  const update = () => {
    const count = input.valueAsNumber;
    const batch = count > 1;
    const valid = input.validity.valid;
    minus.disabled = count <= 1;
    plus.disabled = count >= 64;
    save.disabled = !valid;
    save.innerHTML =
      icon("download") +
      (!valid
        ? t("Download", "下载")
        : batch
          ? t("Download ZIP", "下载邀请包 ZIP")
          : t("Download invitation", "下载邀请文件"));
    $("#handoff").textContent = batch
      ? t(
          "Extract the ZIP here. Privately send one numbered JSON file to each person.",
          "在总控解压 ZIP，按编号给每位机主私下传一份 JSON。",
        )
      : t(
          "Privately send this invitation to the owner of one trusted computer.",
          "将这份邀请私下传给一台可信电脑的机主。",
        );
    $("#invite-safety").innerHTML = hint(
      !valid
        ? t("Enter a whole number from 1 to 64.", "请输入 1 至 64 的整数。")
        : batch
          ? t(
              `Keep the ZIP private. It contains ${count} one-time credentials. Never send the whole archive or save it in your project.`,
              `ZIP 内含 ${count} 份一次性凭据。请勿转发整个压缩包，也不要放进项目目录。`,
            )
          : t(
              "The worker must be able to reach this hub. Keep invitation files outside your project.",
              "执行端必须能连接总控。请勿公开邀请文件或将其放入项目。",
            ),
      batch || !valid ? "warn" : "info",
    );
  };
  minus.onclick = () => {
    input.stepDown();
    update();
  };
  plus.onclick = () => {
    input.stepUp();
    update();
  };
  input.oninput = update;
  update();
  updateCount();
});
function updateCount() {
  const box = $("#invite-manage");
  if (!box) return;
  const n = ctx.board.invitation_count;
  box.hidden = !n;
  box.querySelector("small").textContent = fmt(n) + t(" unused", " 份未用");
}
on("download-invite", async (_, btn) => {
  const input = $("#invite-count");
  if (!input.reportValidity()) return;
  const count = input.valueAsNumber;
  const batch = count > 1;
  const minus = $("#fewer"),
    plus = $("#more");
  input.disabled = minus.disabled = plus.disabled = true;
  try {
    const blob = batch ? await api("pair_batch", { count }) : await api("pair");
    if (batch) {
      download(`loomfleet-${Date.now()}.invites.zip`, blob);
    } else {
      const { reference } = JSON.parse(await blob.text());
      download(`loomfleet-${reference || Date.now()}.invite.json`, blob);
    }
    notify(
      batch
        ? t(
            `${count} invitations created. Extract the ZIP here.`,
            `已生成 ${count} 份邀请。请在总控解压 ZIP。`,
          )
        : t(
            "Invitation created. Give it to one trusted worker.",
            "邀请已生成，请只交给一台可信设备。",
          ),
    );
    await ctx.refresh();
    updateCount();
  } finally {
    if (btn.isConnected) {
      input.disabled = false;
      minus.disabled = count <= 1;
      plus.disabled = count >= 64;
    }
  }
});

async function showPending(query = "", trigger) {
  const { items, legacy } = await api("invitations");
  // An operator can close the sheet or navigate away during a refresh.
  if (trigger && (!trigger.isConnected || !trigger.closest("dialog[open]")))
    return;
  const n = items.length + legacy;
  dialog(
    t("Unused invitations", "未使用的邀请"),
    `<p>${t("Match the reference in a filename to expire just that invitation. Paired devices stay connected.", "按文件名里的编号单独作废邀请。已配对的设备会保持连接。")}</p>
    ${legacy ? hint(t(`${legacy} older invitations have no reference. They can be expired together with all others.`, `有 ${legacy} 份旧邀请没有编号，可通过「全部作废」一并清除。`)) : ""}
    ${items.length ? field(t("Reference or filename", "编号或文件名"), "find-invite", `<input id="find-invite" type="search" maxlength="120" autocomplete="off" spellcheck="false" value="${h(query)}">`) : ""}
    <small id="pending-count" role="status"></small>
    <div id="pending-list"></div>`,
    button(t("Refresh", "刷新"), "refresh-invites", "refresh") +
      button(
        t("Expire all", "全部作废"),
        "invalidate",
        "x",
        "text-danger",
        "",
        n ? "" : "disabled",
      ) +
      button(t("Done", "完成"), "close", "check", "primary"),
    "sheet",
    "narrow",
  );
  const input = $("#find-invite");
  $("#sheet [data-do=invalidate]").pendingInvites = { items, legacy };
  function render() {
    const q = input?.value.trim().toLowerCase() || "";
    const visible = items.filter((item) =>
      `loomfleet-${item.reference}.invite.json`.includes(q),
    );
    $("#pending-count").textContent = n
      ? t(
          `${visible.length} shown · ${n} unused`,
          `显示 ${visible.length} 份 · 共 ${n} 份未用`,
        )
      : t("No unused invitations.", "当前没有待使用的邀请。");
    $("#pending-list").innerHTML = visible
      .map(
        ({ reference, expires }) =>
          `<div class="grant"><div><code>${h(reference)}</code><small>${t("Expires ", "到期于 ")}${h(timestamp(expires))}</small></div>${button(t("Expire", "作废"), "expire-invite", "x", "small text-danger", reference, `aria-label="${t("Expire", "作废")} ${h(reference)}"`)}</div>`,
      )
      .join("");
  }
  if (input) input.oninput = render;
  render();
}
on("pending-invites", (_, btn) =>
  showPending("", btn.closest("dialog") ? btn : null),
);
on("refresh-invites", (_, btn) => showPending($("#find-invite")?.value, btn));
on("expire-invite", async (reference, btn) => {
  const q = $("#find-invite")?.value;
  if (
    !(await confirmDialog(
      t("Expire this invitation?", "作废这一份邀请？"),
      t(
        `Only ${reference} will stop working. All other invitations and paired workers are unaffected.`,
        `仅作废 ${reference}。其他邀请和已配对的设备均不受影响。`,
      ),
      t("Expire", "确认作废"),
      true,
    ))
  )
    return;
  const { expired } = await api("expire_invite", { reference });
  await showPending(q, btn);
  notify(
    expired
      ? t("Invitation expired.", "已作废这份邀请。")
      : t(
          "This invitation has already been used or expired.",
          "这份邀请已经使用或失效。",
        ),
  );
  await ctx.refresh();
});
on("invalidate", async (_, btn) => {
  if (
    !(await confirmDialog(
      t("Expire all unused invitations?", "作废所有未使用的邀请？"),
      t(
        "This includes invitations hidden by a search. Paired workers stay connected.",
        "所有未用邀请都将失效，包括搜索时隐藏的邀请。已配对设备会保持连接。",
      ),
      t("Expire all", "确认全部作废"),
      true,
    ))
  )
    return;
  const result = await api("invalidate", { expected: btn.pendingInvites });
  await showPending("", btn);
  if (result.changed)
    notify(
      t(
        "Invitations changed. Review the updated list before expiring all.",
        "邀请列表有变化，请核对后再决定是否全部作废。",
      ),
      true,
    );
  await ctx.refresh();
});
