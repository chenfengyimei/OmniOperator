const IMAGE_TYPES = new Set(["image/png", "image/jpeg", "image/webp", "image/gif"]);
const MAX_PREVIEW_BYTES = 16 * 1024 * 1024;

export function imageDataUrl(blob, type = blob.type) {
  if (!IMAGE_TYPES.has(type) || !blob.size || blob.size > MAX_PREVIEW_BYTES) {
    throw new Error("图片格式或大小超出预览范围。");
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.addEventListener("load", () => resolve(reader.result), { once: true });
    reader.addEventListener("error", () => reject(new Error("无法读取图片预览。")), { once: true });
    reader.readAsDataURL(blob.type === type ? blob : new Blob([blob], { type }));
  });
}
