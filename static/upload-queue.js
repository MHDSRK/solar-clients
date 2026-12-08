"use strict";

async function runUploadQueue(queue, uploadFile, onProgress) {
  let uploaded = 0;
  for (let index = 0; index < queue.files.length; index += 1) {
    const item = queue.files[index];
    if (item.status === "success") continue;
    item.status = "uploading";
    item.error = "";
    if (onProgress) onProgress(item, index, queue);
    try {
      await uploadFile(item, index, queue);
      item.status = "success";
      uploaded += 1;
    } catch (error) {
      item.status = "failed";
      item.error = error && error.message ? error.message : "Upload failed.";
      if (error && error.stopQueue) break;
    }
  }
  return {
    uploaded,
    failed: queue.files.filter(item => item.status === "failed").length,
    pending: queue.files.filter(item => item.status === "pending").length,
  };
}

if (typeof window !== "undefined") {
  window.SolarUploadQueue = { run: runUploadQueue };
}
if (typeof module !== "undefined" && module.exports) {
  module.exports = { runUploadQueue };
}
