export const MAX_GALAXY_RENDER_PIXELS = 5_000_000;
const MIN_RENDER_DPR = 0.75;
const LARGE_VIEWPORT_PIXELS = 2_560 * 1_440;

export function selectGalaxyQualityProfile({
  coarsePointer = false,
  deviceMemory = 8,
  devicePixelRatio = 1,
  finePointer = true,
  hardwareConcurrency = 8,
  height,
  reducedMotion = false,
  saveData = false,
  smallScreen = false,
  width,
}) {
  const limitedDevice = hardwareConcurrency <= 4 || deviceMemory <= 4;
  const reducedQuality = smallScreen || coarsePointer || limitedDevice || saveData;
  const viewportPixels = Math.max(width * height, 1);
  const pixelBudgetDpr = Math.sqrt(MAX_GALAXY_RENDER_PIXELS / viewportPixels);
  const dpr = Math.max(
    MIN_RENDER_DPR,
    Math.min(devicePixelRatio, reducedQuality ? 1 : 1.5, pixelBudgetDpr),
  );
  const largeViewport = viewportPixels >= LARGE_VIEWPORT_PIXELS;

  return {
    dpr: reducedMotion ? 1 : dpr,
    fps: reducedMotion ? 0 : saveData ? 24 : reducedQuality || largeViewport ? 30 : 60,
    interactive: !reducedMotion && !saveData && !coarsePointer && finePointer,
    lowPower: reducedQuality,
    quality: saveData ? 0.52 : reducedQuality ? 0.64 : 1,
  };
}
