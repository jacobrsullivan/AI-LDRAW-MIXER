/**
 * Client-side reference photo downscaler (`photoDownscale.ts`).
 *
 * Keeps Route B Photo-to-Brick JSON payloads comfortably below Vercel's 4.5 MB Function request
 * body limit while leaving small/normal images (`<= 1.8 MB`) byte-for-byte untouched.
 */

export const VERCEL_SAFE_RAW_IMAGE_BYTES = 1_800_000;
export const VERCEL_MAX_IMAGE_DIM = 1600;
export const VERCEL_SAFE_DATA_URL_CHARS = 3_100_000;

export function readFileAsDataUrl(file: Blob): Promise<string> {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(reader.error || new Error('Failed to read image file.'));
    reader.readAsDataURL(file);
  });
}

export function computeScaledDimensions(
  width: number,
  height: number,
  maxDim: number = VERCEL_MAX_IMAGE_DIM
): { width: number; height: number } {
  if (width <= 0 || height <= 0) return { width: 1, height: 1 };
  const longest = Math.max(width, height);
  if (longest <= maxDim) return { width: Math.round(width), height: Math.round(height) };
  const scale = maxDim / longest;
  return {
    width: Math.max(1, Math.round(width * scale)),
    height: Math.max(1, Math.round(height * scale)),
  };
}

export async function preparePhotoDataUrlForUpload(
  file: File,
  opts?: { maxDim?: number; maxRawBytes?: number }
): Promise<string> {
  const maxDim = opts?.maxDim ?? VERCEL_MAX_IMAGE_DIM;
  const maxRawBytes = opts?.maxRawBytes ?? VERCEL_SAFE_RAW_IMAGE_BYTES;
  const originalDataUrl = await readFileAsDataUrl(file);
  if (file.size <= maxRawBytes && originalDataUrl.length <= VERCEL_SAFE_DATA_URL_CHARS) {
    return originalDataUrl;
  }
  if (typeof document === 'undefined' || typeof Image === 'undefined') {
    return originalDataUrl;
  }

  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error('Could not decode reference image.'));
      el.src = originalDataUrl;
    });
    const scaled = computeScaledDimensions(img.naturalWidth || img.width, img.naturalHeight || img.height, maxDim);
    const canvas = document.createElement('canvas');
    canvas.width = scaled.width;
    canvas.height = scaled.height;
    const ctx = canvas.getContext('2d');
    if (!ctx) return originalDataUrl;
    // Composite onto clean white before JPEG fallback so transparent PNG silhouettes never turn black
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, scaled.width, scaled.height);
    ctx.drawImage(img, 0, 0, scaled.width, scaled.height);

    for (const quality of [0.86, 0.74, 0.62]) {
      const candidate = canvas.toDataURL('image/jpeg', quality);
      if (candidate && candidate.startsWith('data:image/') && candidate.length <= VERCEL_SAFE_DATA_URL_CHARS) {
        return candidate;
      }
    }
    const fallback = canvas.toDataURL('image/jpeg', 0.5);
    return fallback && fallback.startsWith('data:image/') ? fallback : originalDataUrl;
  } catch {
    return originalDataUrl;
  }
}
