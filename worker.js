"use strict";
importScripts("checks.js");
self.onmessage = async ({ data }) => {
  try {
    self.postMessage({
      ok: true,
      result: await checkSample(data.job, data.sample),
    });
  } catch {
    self.postMessage({ ok: false });
  }
};
