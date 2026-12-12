import { test } from "node:test";
import assert from "node:assert/strict";
import { checkForUpdate, compareVersions, UPDATE_INTERVAL_MS, UPDATE_MANIFEST_URL } from "../lib/updates.js";

function memory(initial = {}) {
  let data = initial;
  return { get: async () => data, set: async (v) => { data = { ...data, ...v }; } };
}

test("Chrome version components compare numerically and invalid versions are rejected", () => {
  assert.equal(compareVersions("0.10.0", "0.9.9"), 1);
  assert.equal(compareVersions("1.0", "1.0.0"), 0);
  assert.equal(compareVersions("0.5.0", "0.6.0"), -1);
  assert.equal(compareVersions("1.0-beta", "1.0"), null);
});

test("update check caches the public version and respects the installed version", async () => {
  const storage = memory();
  let calls = 0;
  const fetchImpl = async (url) => {
    assert.equal(url, UPDATE_MANIFEST_URL);
    calls++;
    return { ok: true, json: async () => ({ version: "0.7.0" }) };
  };
  assert.equal(await checkForUpdate("0.6.0", { storage, fetchImpl, now: 1000 }), "0.7.0");
  assert.equal(await checkForUpdate("0.7.0", { storage, fetchImpl, now: 2000 }), null);
  assert.equal(calls, 1);
  assert.equal(await checkForUpdate("0.6.0", { storage, fetchImpl, now: 1000 + UPDATE_INTERVAL_MS }), "0.7.0");
  assert.equal(calls, 2);
});

test("network errors and invalid responses never block the extension", async () => {
  for (const fetchImpl of [async () => { throw new Error("offline"); }, async () => ({ ok: false }), async () => ({ ok: true, json: async () => ({ version: "invalid" }) })]) {
    assert.equal(await checkForUpdate("0.6.0", { storage: memory(), fetchImpl }), null);
  }
});
