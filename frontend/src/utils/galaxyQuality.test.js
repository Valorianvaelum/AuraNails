import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { URL } from "node:url";

import { MAX_GALAXY_RENDER_PIXELS, selectGalaxyQualityProfile } from "./galaxyQuality.js";

function renderedPixels(width, height, dpr) {
  return Math.round(width * height * dpr * dpr);
}

test("mantiene 1080p HiDPI dentro del presupuesto a 60 FPS", () => {
  const profile = selectGalaxyQualityProfile({ width: 1920, height: 1080, devicePixelRatio: 2 });

  assert.equal(profile.dpr, 1.5);
  assert.equal(profile.fps, 60);
  assert.ok(renderedPixels(1920, 1080, profile.dpr) <= MAX_GALAXY_RENDER_PIXELS);
});

test("limita 1440p y 4K a 30 FPS y cinco millones de píxeles", () => {
  for (const [width, height] of [[2560, 1440], [3840, 2160]]) {
    const profile = selectGalaxyQualityProfile({ width, height, devicePixelRatio: 2 });

    assert.equal(profile.fps, 30);
    assert.ok(renderedPixels(width, height, profile.dpr) <= MAX_GALAXY_RENDER_PIXELS + 1);
  }
});

test("reduce calidad en mobile", () => {
  const profile = selectGalaxyQualityProfile({
    width: 390,
    height: 844,
    devicePixelRatio: 3,
    smallScreen: true,
  });

  assert.equal(profile.dpr, 1);
  assert.equal(profile.fps, 30);
  assert.equal(profile.lowPower, true);
});

test("desactiva animación con reduced motion", () => {
  const profile = selectGalaxyQualityProfile({
    width: 1920,
    height: 1080,
    devicePixelRatio: 2,
    reducedMotion: true,
  });

  assert.equal(profile.fps, 0);
});

test("respeta save-data con perfil de 24 FPS", () => {
  const profile = selectGalaxyQualityProfile({
    width: 1366,
    height: 768,
    devicePixelRatio: 1,
    saveData: true,
  });

  assert.equal(profile.fps, 24);
  assert.equal(profile.quality, 0.52);
});

test("el renderer y el shader no dependen de input del puntero", () => {
  const component = readFileSync(
    new URL("../components/AuraGalaxyBackground.jsx", import.meta.url),
    "utf8",
  );
  const shader = readFileSync(new URL("../shaders/auraGalaxyShader.js", import.meta.url), "utf8");
  const userInputPattern = /pointermove|mousemove|touchmove|deviceorientation|uPointer|cursorHalo/i;

  assert.doesNotMatch(component, userInputPattern);
  assert.doesNotMatch(shader, userInputPattern);
});
