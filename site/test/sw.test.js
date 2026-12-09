import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

// Run sw.js against minimal fakes and dispatch one fetch event.
async function dispatch({ url, cached, online }) {
  const handlers = {};
  const store = new Map(cached ? [[url, cached]] : []);
  const waits = [];
  class Res {
    constructor(body, ok = true) { this.body = body; this.ok = ok; }
    clone() { return new Res(this.body, this.ok); }
    static error() { const r = new Res("error", false); r.isError = true; return r; }
  }
  const sandbox = {
    self: { addEventListener: (n, f) => (handlers[n] = f), skipWaiting() {}, clients: { claim() {} } },
    location: { origin: "https://site.example" },
    URL,
    Response: Res,
    caches: {
      match: async (req) => store.get(req.url),
      open: async () => ({ put: async (req, res) => store.set(req.url, res), addAll: async () => {} }),
      keys: async () => [], delete: async () => true,
    },
    fetch: async () => { if (!online) throw new TypeError("offline"); return new Res("fresh"); },
  };
  vm.runInNewContext(fs.readFileSync(new URL("../sw.js", import.meta.url), "utf8"), sandbox);
  let response;
  handlers.fetch({
    request: { method: "GET", url },
    respondWith: (p) => (response = p),
    waitUntil: (p) => waits.push(p),
  });
  const res = await response;
  await Promise.all(waits); // a rejected background refresh would throw here
  return { res, store };
}

const A = "https://site.example/app.js";

test("shell file served from cache while offline, without an unhandled rejection", async () => {
  const hit = { body: "cached", ok: true };
  const { res } = await dispatch({ url: A, cached: hit, online: false });
  assert.equal(res, hit);
});

test("uncached image offline yields an error response, not a rejection", async () => {
  const { res } = await dispatch({ url: "https://site.example/img/0123456789ab.jpg", online: false });
  assert.equal(res.isError, true);
});

test("online fetch of an uncached file returns the network copy and caches it", async () => {
  const { res, store } = await dispatch({ url: A, online: true });
  assert.equal(res.body, "fresh");
  assert.ok(store.has(A));
});

test("feed.json falls back to the last cached copy offline", async () => {
  const url = "https://site.example/feed.json";
  const hit = { body: "old feed", ok: true };
  const { res } = await dispatch({ url, cached: hit, online: false });
  assert.equal(res, hit);
});
