import assert from "node:assert/strict";
import test from "node:test";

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

test("reduce calidad e interacción en mobile", () => {
  const profile = selectGalaxyQualityProfile({
    width: 390,
    height: 844,
    devicePixelRatio: 3,
    smallScreen: true,
    coarsePointer: true,
    finePointer: false,
  });

  assert.equal(profile.dpr, 1);
  assert.equal(profile.fps, 30);
  assert.equal(profile.interactive, false);
  assert.equal(profile.lowPower, true);
});

test("desactiva animación e interacción con reduced motion", () => {
  const profile = selectGalaxyQualityProfile({
    width: 1920,
    height: 1080,
    devicePixelRatio: 2,
    reducedMotion: true,
  });

  assert.equal(profile.fps, 0);
  assert.equal(profile.interactive, false);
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
  assert.equal(profile.interactive, false);
});
