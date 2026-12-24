// Standalone loopback page. No account, HTTP calls, storage or camera on load.
(() => {
  const $ = (s) => document.querySelector(s);
  const match = /^#(zh|en)-([0-9a-f-]{36})$/.exec(location.hash);
  history.replaceState(null, "", location.pathname);
  const zh = (match?.[1] || navigator.language).startsWith("zh");
  const t = (en, cn) => (zh ? cn : en);
  document.documentElement.lang = zh ? "zh-CN" : "en";
  document.documentElement.dataset.theme = matchMedia(
    "(prefers-color-scheme: dark)",
  ).matches
    ? "dark"
    : "light";
  document.title = $("h1").textContent = t(
    "Scan the Android response",
    "扫描手机回执",
  );
  $("#scan-intro").textContent = t(
    "Show the response QR code to this computer’s camera, or open an image of the code. Images never leave this window.",
    "将手机上的回执二维码对准电脑摄像头，或选取一张二维码图片。图像只在此窗口识别。",
  );
  const feedback = $("#scan-feedback");
  const start = $("#camera");
  const picture = $("#picture");
  const file = $("#image");
  const video = $("video");
  const finish = $("#quit");
  const cameraLabel = t("Use camera", "使用摄像头");
  const ended = t(
    "Return to the hub to start a new scan.",
    "请回到电脑总控，重新开启扫码。",
  );
  start.textContent = cameraLabel;
  picture.textContent = t("Choose image", "选择图片");
  finish.textContent = t("Close", "关闭");
  finish.onclick = () => window.close();
  if (!match || !window.BroadcastChannel || !window.jsQR) {
    feedback.textContent = ended;
    return;
  }
  const channel = new BroadcastChannel("loom-scan-" + match[2]);
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  let session = 0,
    frame,
    deadline,
    connected = false,
    done = false,
    sent = false;
  function stopVideo() {
    session++;
    clearTimeout(frame);
    video.srcObject?.getTracks().forEach((t) => t.stop());
    video.srcObject = null;
    video.hidden = true;
    canvas.width = canvas.height = 0;
    start.textContent = cameraLabel;
  }
  function close(reason) {
    if (done) return;
    done = true;
    clearTimeout(deadline);
    stopVideo();
    if (!sent) channel.postMessage("cancelled");
    channel.close();
    start.disabled = picture.disabled = true;
    feedback.textContent = reason;
  }
  function timer(delay) {
    clearTimeout(deadline);
    deadline = setTimeout(() => close(ended), delay);
  }
  window.addEventListener("pagehide", () => close(ended));
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && video.srcObject) {
      stopVideo();
      feedback.textContent = t("Camera paused.", "摄像头已关闭。");
    }
  });
  finish.onclick = () => {
    close(ended);
    window.close();
  };
  channel.onmessage = ({ data }) => {
    if (data === "ready" && !connected) {
      connected = true;
      start.disabled = picture.disabled = false;
      timer(120000);
    } else if (data === "received" && sent) {
      close(
        t(
          "Response delivered. Return to your hub.",
          "已读取回执，请回到总控继续。",
        ),
      );
      window.close();
    } else if (data === "cancel") close(ended);
  };
  channel.postMessage("ready");
  timer(5000);
  function decode(source, w, h) {
    if (!w || !h || done || sent) return false;
    const resize = Math.min(1, 1440 / Math.max(w, h));
    const width = (canvas.width = Math.max(1, Math.floor(w * resize)));
    const height = (canvas.height = Math.max(1, Math.floor(h * resize)));
    ctx.drawImage(source, 0, 0, width, height);
    const pixels = ctx.getImageData(0, 0, width, height);
    const qr = jsQR(pixels.data, width, height, {
      inversionAttempts: "dontInvert",
    });
    if (!qr) return false;
    if (qr.data.length > 32768 || !/^LFA1\.[A-Za-z0-9_-]+$/.test(qr.data)) {
      feedback.textContent = t(
        "Use the response shown on your phone, not the hub’s invitation.",
        "请扫描手机上的回执码，电脑上的邀请在这里无效。",
      );
      return false;
    }
    stopVideo();
    picture.disabled = start.disabled = sent = true;
    channel.postMessage(qr.data);
    timer(4000);
    return true;
  }
  start.onclick = async () => {
    if (video.srcObject) {
      stopVideo();
      feedback.textContent = "";
      return;
    }
    const request = ++session;
    start.disabled = true;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 960 } },
        audio: false,
      });
      if (done || request !== session || document.hidden) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      video.srcObject = stream;
      video.hidden = false;
      await video.play();
      if (request !== session) return;
      start.textContent = t("Stop camera", "关闭摄像头");
      feedback.textContent = t(
        "Keep the whole square in view. Adjust the distance until it’s sharp.",
        "请让二维码完整入镜，调整距离直到画面清晰。",
      );
      function read() {
        if (request !== session || done) return;
        try {
          if (decode(video, video.videoWidth, video.videoHeight)) return;
        } catch {
          stopVideo();
          feedback.textContent = t(
            "Scan failed. Try an image or paste the response.",
            "扫码失败。可选取图片或在总控粘贴回执。",
          );
          return;
        }
        frame = setTimeout(read, 200);
      }
      read();
    } catch {
      if (request !== session) return;
      stopVideo();
      feedback.textContent = t(
        "Camera unavailable. Choose an image or paste the response on the hub.",
        "摄像头不可用，请选择图片或回总控粘贴回执。",
      );
    } finally {
      if (!done && !sent) start.disabled = false;
    }
  };
  picture.onclick = () => {
    stopVideo();
    file.click();
  };
  file.onchange = async () => {
    const f = file.files[0];
    file.value = "";
    if (!f || done) return;
    const request = ++session;
    let bitmap;
    try {
      if (
        f.size > 8 * 1024 * 1024 ||
        !["image/jpeg", "image/png", "image/webp"].includes(f.type)
      )
        throw new Error();
      bitmap = await createImageBitmap(f);
      if (request !== session) return;
      feedback.textContent = "";
      if (!decode(bitmap, bitmap.width, bitmap.height) && !feedback.textContent)
        throw new Error();
    } catch {
      if (request === session)
        feedback.textContent = t(
          "No response found. Choose a clear PNG, JPEG or WebP under 8 MB.",
          "没有识别到回执，请选清晰的 PNG、JPEG 或 WebP，大小不超过 8 MB。",
        );
    } finally {
      bitmap?.close();
      canvas.width = canvas.height = 0;
    }
  };
})();
