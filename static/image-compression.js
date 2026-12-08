"use strict";

const MAX_IMAGE_UPLOAD_BYTES = 3 * 1024 * 1024;

async function loadImageForCompression(file) {
  if (typeof createImageBitmap === "function") {
    try {
      return await createImageBitmap(file);
    } catch (error) {
      if (error.name !== "InvalidStateError" && error.name !== "NotSupportedError") throw error;
    }
  }
  const url = URL.createObjectURL(file);
  try {
    const image = await new Promise((resolve, reject) => {
      const element = new Image();
      element.onload = () => resolve(element);
      element.onerror = () => reject(new Error("Could not read the selected image."));
      element.src = url;
    });
    image.close = () => URL.revokeObjectURL(url);
    return image;
  } catch (error) {
    URL.revokeObjectURL(url);
    throw error;
  }
}

function canvasBlob(canvas, quality) {
  return new Promise((resolve, reject) => {
    canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error("Could not compress the selected image.")),
      "image/jpeg", quality);
  });
}

async function compressImageFile(file) {
  let image;
  try {
    image = await loadImageForCompression(file);
  } catch {
    throw new Error("Could not read the selected image for compression. Use a JPEG, PNG or WebP file.");
  }
  try {
    const sourceMaxDimension = Math.max(image.width, image.height);
    const dimensionTargets = [Math.min(sourceMaxDimension, 5000)];
    for (const target of [4500, 4000, 3500, 3000, 2500, 2000]) {
      if (target < sourceMaxDimension && target < dimensionTargets[dimensionTargets.length - 1]) {
        dimensionTargets.push(target);
      }
    }
    for (const maxDimension of dimensionTargets) {
      const scale = Math.min(1, maxDimension / Math.max(image.width, image.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(image.width * scale));
      canvas.height = Math.max(1, Math.round(image.height * scale));
      const context = canvas.getContext("2d");
      if (!context) throw new Error("Image compression is unavailable in this browser.");
      context.drawImage(image, 0, 0, canvas.width, canvas.height);
      for (const quality of [0.94, 0.9, 0.86, 0.82, 0.78]) {
        const blob = await canvasBlob(canvas, quality);
        if (blob.size <= MAX_IMAGE_UPLOAD_BYTES) {
          const baseName = file.name.replace(/\.[^.]+$/, "") || "document-image";
          return new File([blob], baseName + ".jpg", {
            type: "image/jpeg",
            lastModified: file.lastModified,
          });
        }
      }
    }
  } finally {
    image.close?.();
  }
  throw new Error("This image is too large to compress clearly under the 3 MiB upload limit.");
}

if (typeof window !== "undefined") {
  window.SolarImageCompression = {
    compress: compressImageFile,
    maxBytes: MAX_IMAGE_UPLOAD_BYTES,
  };
}
if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    compressImageFile,
    MAX_IMAGE_UPLOAD_BYTES,
  };
}
