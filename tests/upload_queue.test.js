"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const { runUploadQueue } = require("../static/upload-queue.js");

test("keeps successful files and retries only failed or pending files", async () => {
  const queue = {
    files: [
      { file: { name: "already-uploaded.pdf" }, status: "success", error: "" },
      { file: { name: "retry.pdf" }, status: "failed", error: "Temporary failure" },
      { file: { name: "pending.pdf" }, status: "pending", error: "" },
    ],
  };
  const firstAttempt = [];
  const firstResult = await runUploadQueue(queue, async item => {
    firstAttempt.push(item.file.name);
    if (item.file.name === "retry.pdf") throw new Error("Temporary failure");
  });
  assert.deepEqual(firstAttempt, ["retry.pdf", "pending.pdf"]);
  assert.deepEqual(firstResult, { uploaded: 1, failed: 1, pending: 0 });
  assert.deepEqual(queue.files.map(item => item.status), ["success", "failed", "success"]);

  const retryAttempt = [];
  const retryResult = await runUploadQueue(queue, async item => {
    retryAttempt.push(item.file.name);
  });
  assert.deepEqual(retryAttempt, ["retry.pdf"]);
  assert.deepEqual(retryResult, { uploaded: 1, failed: 0, pending: 0 });
  assert.deepEqual(queue.files.map(item => item.status), ["success", "success", "success"]);
});

test("a conflict can stop a batch without losing unattempted files", async () => {
  const queue = {
    files: [
      { file: { name: "conflicted.pdf" }, status: "pending", error: "" },
      { file: { name: "not-attempted.pdf" }, status: "pending", error: "" },
    ],
  };
  const result = await runUploadQueue(queue, async () => {
    const error = new Error("Could not reload the latest client.");
    error.stopQueue = true;
    throw error;
  });
  assert.deepEqual(result, { uploaded: 0, failed: 1, pending: 1 });
  assert.deepEqual(queue.files.map(item => item.status), ["failed", "pending"]);
});
