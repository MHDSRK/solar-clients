"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const { compressImageFile, MAX_IMAGE_UPLOAD_BYTES } = require("../static/image-compression.js");

const originalGlobals = {
  document: global.document,
  createImageBitmap: global.createImageBitmap,
  File: global.File,
};

function installBrowserMocks({ width, height, sizeForQuality }) {
  const calls = [];
  let closed = false;
  global.createImageBitmap = async () => ({ width, height, close: () => { closed = true; } });
  global.File = class TestFile extends Blob {
    constructor(parts, name, options) {
      super(parts, options);
      this.name = name;
      this.lastModified = options.lastModified;
    }
  };
  global.document = {
    createElement(tag) {
      assert.equal(tag, "canvas");
      const canvas = {
        width: 0,
        height: 0,
        getContext: () => ({ drawImage: () => {} }),
        toBlob(callback, type, quality) {
          calls.push({ width: canvas.width, height: canvas.height, type, quality });
          const size = sizeForQuality(quality);
          callback(typeof size === "number"
            ? new Blob([new Uint8Array(size)], { type })
            : size);
        },
      };
      return canvas;
    },
  };
  return { calls, wasClosed: () => closed };
}

test.after(() => {
  global.document = originalGlobals.document;
  global.createImageBitmap = originalGlobals.createImageBitmap;
  global.File = originalGlobals.File;
});

test("compresses oversized gallery images under 3 MiB without needless downscaling", async () => {
  const mocks = installBrowserMocks({
    width: 4000,
    height: 3000,
    sizeForQuality: quality => quality === 0.94
      ? MAX_IMAGE_UPLOAD_BYTES + 1
      : MAX_IMAGE_UPLOAD_BYTES - 128,
  });
  const source = { name: "equipment.png", lastModified: 123 };
  const result = await compressImageFile(source);

  assert.equal(result.name, "equipment.jpg");
  assert.equal(result.type, "image/jpeg");
  assert.equal(result.lastModified, 123);
  assert.ok(result.size <= MAX_IMAGE_UPLOAD_BYTES);
  assert.deepEqual(mocks.calls.map(call => call.quality), [0.94, 0.9]);
  assert.deepEqual(mocks.calls.map(call => [call.width, call.height]), [[4000, 3000], [4000, 3000]]);
  assert.ok(mocks.wasClosed());
});

test("reports a clear error when compression cannot safely fit the upload limit", async () => {
  const mocks = installBrowserMocks({
    width: 800,
    height: 600,
    sizeForQuality: () => ({ size: MAX_IMAGE_UPLOAD_BYTES + 1 }),
  });
  await assert.rejects(
    compressImageFile({ name: "large-photo.webp", lastModified: 123 }),
    /too large to compress clearly under the 3 MiB upload limit/,
  );
  assert.equal(mocks.calls.length, 5);
  assert.ok(mocks.wasClosed());
});
