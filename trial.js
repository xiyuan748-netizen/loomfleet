"use strict";

const composer = document.querySelector("#composer");
const stage = document.querySelector("#stage");
const line = document.querySelector("#line");
const result = document.querySelector("#result");
const response = document.querySelector("#response");
const zh = document.documentElement.lang.startsWith("zh");

function update() {
  result.textContent = "";
  response.hidden = !stage.value;
  line.textContent = stage.value
    ? ["Loomfleet", zh ? "双机试用" : "Two computers", stage.value].join(" · ")
    : "";
}

document.querySelector("#copy-status").addEventListener("click", async () => {
  const message = line.textContent;
  if (!message) return;
  try {
    await navigator.clipboard.writeText(message);
    if (message !== line.textContent) return;
    result.textContent = zh
      ? "已复制。仅在讨论区提交后才会公开。"
      : "Copied. Only a comment you submit will be public.";
  } catch {
    if (message !== line.textContent) return;
    const selection = window.getSelection();
    if (selection) selection.selectAllChildren(line);
    result.textContent = zh
      ? "请手动复制上方的反馈。"
      : "Use your device’s Copy action on the feedback above.";
  }
});
stage.addEventListener("change", update);
window.addEventListener("pageshow", update);
update();
composer.hidden = false;

const video = document.querySelector("#watch video");
if (video) {
  const chapters = document.querySelector("#chapters");
  chapters.hidden = false;
  chapters.addEventListener("click", async (event) => {
    const chapter = event.target.closest("button[data-time]");
    if (!chapter) return;
    if (video.getBoundingClientRect().bottom > window.innerHeight)
      video.scrollIntoView({ block: "center" });
    try {
      video.currentTime = Number(chapter.dataset.time);
      await video.play();
    } catch {
      // Built-in controls and the MP4 download remain available.
      video.focus();
    }
  });
}
