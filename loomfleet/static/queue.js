// Operator-only queue data. Phone sessions have their own scoped task list.
import {
  boxIcon,
  button,
  ctx,
  fmt,
  h,
  lang,
  nodeName,
  reason,
  t,
} from "./common.js";

const labels = {
  task_paused: t("Task paused", "任务已暂停"),
  fleet_paused: t("Queue paused", "队列已暂停"),
  retry_delay: t("Waiting to retry", "等待重试"),
  daily_limit: t("Daily model limit reached", "已达每日模型额度"),
  no_workers: t("No eligible workers", "没有可用设备"),
  offline: t("Selected workers offline", "所选设备离线"),
  worker_paused: t("Selected workers paused", "所选设备已暂停"),
  worker_policy: t("Blocked by worker permissions", "设备权限受限"),
  missing_tool: t("Tool unavailable", "缺少工具"),
  missing_skill: t("Skill unavailable", "缺少技能"),
  missing_model: t("Agent unavailable", "缺少匹配的 Agent"),
  busy: t("Eligible workers busy", "匹配的设备忙碌"),
  parallel_limit: t("Concurrency limit reached", "已达并发上限"),
  dispatching: t("Awaiting pickup", "等待领取"),
};
const shortReason = (why) =>
  why === "daily_limit" && ctx.board?.cap === 0
    ? t("Model dispatch paused", "模型派发已暂停")
    : labels[why] || why;

// Include seconds for short policies and the year for long ones.
function cutoff(ts, next = false) {
  if (ts === null) return t("No queue deadline", "排队不限时");
  const date = new Date(ts * 1000);
  const now = new Date(ctx.board.now * 1000);
  const value = new Intl.DateTimeFormat(lang, {
    ...(now.getFullYear() !== date.getFullYear() ? { year: "numeric" } : {}),
    ...(now.toDateString() !== date.toDateString()
      ? { month: "short", day: "numeric" }
      : {}),
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).format(date);
  return (
    (next
      ? t("Earliest deadline ", "最早截止 ")
      : t("Queue deadline ", "排队截止 ")) + value
  );
}

function waited(since) {
  const age = Math.max(0, ctx.board.now - since);
  if (age < 60) return t("under 1 min", "不足 1 分钟");
  const mins = Math.floor(age / 60);
  const hours = Math.floor(mins / 60);
  const rest = mins % 60;
  return [
    hours && t(fmt(hours) + " h", fmt(hours) + " 小时"),
    rest && t(fmt(rest) + " min", fmt(rest) + " 分钟"),
  ]
    .filter(Boolean)
    .join(" ");
}

export function queueNotice() {
  const q = ctx.board.queue;
  if (
    !q?.queued_tasks ||
    (q.queued_steps === q.reasons.dispatching && q.now - q.oldest_since < 10)
  )
    return "";
  const reasons = Object.entries(q.reasons)
    .sort((a, b) => b[1] - a[1])
    .map(([key, count]) => {
      let label = shortReason(key);
      if (key === "parallel_limit" && count === q.queued_steps)
        label += ` (${fmt(q.running_steps)}/${fmt(q.parallel)})`;
      if (count === q.queued_steps) return label;
      return t(
        `${label} (${fmt(count)} ${count === 1 ? "step" : "steps"})`,
        `${label}（${fmt(count)} 步）`,
      );
    });
  const title = t(
    `${fmt(q.queued_tasks)} ${q.queued_tasks === 1 ? "task" : "tasks"} · ${fmt(q.queued_steps)} ${q.queued_steps === 1 ? "step" : "steps"} queued`,
    `排队中 · ${fmt(q.queued_tasks)} 个任务，${fmt(q.queued_steps)} 步`,
  );
  return `<section class="queue-notice card" aria-label="${t("Queue", "排队情况")}">
    ${boxIcon("clock", "orange")}
    <div><h2>${h(title)}</h2><p>${[...reasons, cutoff(q.next_deadline, true)].map((label) => `<span>${h(label)}</span>`).join("")}</p></div>
    ${button(t("View queue", "查看队列"), "filter", "arrow", "small", "queued")}
  </section>`;
}

export function queueLine(entry, compact = false) {
  if (!entry?.reason) return "";
  const worker =
    entry.worker && ctx.board.nodes[entry.worker] ? nodeName(entry.worker) : "";
  return [compact ? shortReason(entry.reason) : reason(entry), worker]
    .filter(Boolean)
    .join(" · ");
}

export function queueTime(entry, withAge = false) {
  if (!entry || entry.deadline === undefined) return "";
  const age = withAge ? t("Queued for ", "已排队 ") + waited(entry.since) : "";
  const count =
    entry.steps > 1
      ? t(fmt(entry.steps) + " steps", fmt(entry.steps) + " 个步骤")
      : "";
  return [count, age, cutoff(entry.deadline)].filter(Boolean).join(" · ");
}

export function taskError(error) {
  const match = /^Queue deadline reached: ([a-z_]+)$/.exec(error || "");
  if (!match || !Object.hasOwn(labels, match[1])) return error;
  // A historic pause and an exhausted daily budget shared the same reason code.
  const label =
    match[1] === "daily_limit"
      ? t("Model dispatch restricted", "模型派发受限")
      : labels[match[1]];
  return t("Queue deadline reached", "排队超时") + " · " + label;
}
