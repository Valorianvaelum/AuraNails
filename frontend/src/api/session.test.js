import test from "node:test";
import assert from "node:assert/strict";

function storage() {
  const data = new Map();
  return {
    getItem: (key) => data.get(key) ?? null,
    setItem: (key, value) => data.set(key, value),
    removeItem: (key) => data.delete(key),
  };
}

globalThis.localStorage = storage();
globalThis.sessionStorage = storage();
localStorage.setItem("auranails.refreshToken", "legacy");
const session = await import("./session.js");

test("descarta tokens legados persistentes", () => {
  assert.equal(localStorage.getItem("auranails.refreshToken"), null);
  assert.equal(session.hasSession(), false);
});

test("una renovación no revive una sesión cerrada", () => {
  session.saveSession({ access: "a", refresh: "r" });
  const epoch = session.getSessionEpoch();
  session.clearSession();
  assert.equal(session.replaceTokensIfCurrent(epoch, { access: "a2", refresh: "r2" }), false);
  assert.equal(session.hasSession(), false);
});

test("una respuesta tardía no sobrescribe otra cuenta", () => {
  session.saveSession({ access: "a", refresh: "r" });
  const epoch = session.getSessionEpoch();
  session.saveSession({ access: "b", refresh: "s" });
  assert.equal(session.replaceTokensIfCurrent(epoch, { access: "a2", refresh: "r2" }), false);
  assert.equal(session.getRefreshToken(), "s");
  assert.equal(session.replaceTokensIfCurrent(session.getSessionEpoch(), { access: "b2", refresh: "s2" }), true);
  assert.equal(session.getRefreshToken(), "s2");
  session.clearSession();
});
