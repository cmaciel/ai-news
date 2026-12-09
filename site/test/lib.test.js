import test from "node:test";
import assert from "node:assert/strict";
import { filterItems, timeAgo, categoryLabel, safeUrl, sourceLine, CATEGORIES } from "../lib.js";

const items = [
  { id: "a", category: "model_release" },
  { id: "b", category: "optimization" },
  { id: "c", category: "model_release" },
];

test("filterItems: all returns everything", () => {
  assert.equal(filterItems(items, "all").length, 3);
});
test("filterItems: one category", () => {
  assert.deepEqual(filterItems(items, "model_release").map((i) => i.id), ["a", "c"]);
});
test("filterItems: no match returns empty list", () => {
  assert.deepEqual(filterItems(items, "deployment"), []);
});

const now = new Date("2026-12-08T12:00:00Z");
test("timeAgo: under a minute", () => assert.equal(timeAgo("2026-12-08T11:59:40Z", now), "just now"));
test("timeAgo: minutes", () => assert.equal(timeAgo("2026-12-08T11:55:00Z", now), "5 min ago"));
test("timeAgo: hours", () => assert.equal(timeAgo("2026-12-08T10:00:00Z", now), "2h ago"));
test("timeAgo: days", () => assert.equal(timeAgo("2026-12-05T12:00:00Z", now), "3d ago"));
test("timeAgo: future timestamps (clock skew) read as just now", () =>
  assert.equal(timeAgo("2026-12-08T12:05:00Z", now), "just now"));

test("categoryLabel: all nine categories", () => {
  assert.deepEqual(
    ["model_release", "architecture", "optimization", "deployment", "robotics", "research_trend", "industry", "policy", "other"].map(categoryLabel),
    ["Models", "Architecture", "Optimization", "Deployment", "Robotics", "Research", "Industry", "Policy", "Other"],
  );
});
test("categoryLabel: unknown value falls back to Other", () => assert.equal(categoryLabel("nope"), "Other"));
test("CATEGORIES lists the chips in order, without other", () =>
  assert.deepEqual(CATEGORIES, ["model_release", "architecture", "optimization", "deployment", "robotics", "research_trend", "industry", "policy"]));

test("safeUrl: accepts http and https", () => {
  assert.equal(safeUrl("https://example.com/a?b=1"), "https://example.com/a?b=1");
  assert.equal(safeUrl("http://example.com/"), "http://example.com/");
});
test("safeUrl: rejects javascript:, data: and garbage", () => {
  assert.equal(safeUrl("javascript:alert(1)"), null);
  assert.equal(safeUrl("data:text/html,x"), null);
  assert.equal(safeUrl("not a url"), null);
  assert.equal(safeUrl(undefined), null);
});

test("sourceLine: first two sources with signals and a remainder count", () => {
  const s = [
    { name: "Hacker News", signal: "412 pts" },
    { name: "Reddit", signal: "1200 upvotes" },
    { name: "OpenAI", signal: "" },
  ];
  assert.equal(sourceLine(s), "Hacker News 412 pts · Reddit 1200 upvotes · +1 more");
  assert.equal(sourceLine([{ name: "OpenAI", signal: "" }]), "OpenAI");
  assert.equal(sourceLine([]), "");
});

import { safeImage } from "../lib.js";

test("safeImage: only collector thumbnails are accepted", () => {
  assert.equal(safeImage("img/0123456789ab.jpg"), "img/0123456789ab.jpg");
  for (const bad of ["https://evil.example/x.jpg", "//evil.example/x.jpg", "img/../x.jpg", "img/0123456789ab.svg",
    "javascript:alert(1)", "", null, undefined, 7]) {
    assert.equal(safeImage(bad), null, String(bad));
  }
});
