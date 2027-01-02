import assert from "node:assert/strict";
import test from "node:test";
import { matches } from "../src/noteSource.ts";

test("a native search result needs both the active workspace and note index", () => {
  const active = { workspaceId: 12, index: 0 };
  assert.equal(matches({ ...active }, active), true);
  assert.equal(matches({ workspaceId: 13, index: 0 }, active), false);
  assert.equal(matches({ workspaceId: 12, index: 1 }, active), false);
  assert.equal(matches(active), false);
});

test("same-name browser files with identical bytes and dates remain distinct", () => {
  const file = () => new File(["example"], "day.md", { lastModified: 100 });
  const active = file();
  assert.equal(matches(active, active), true);
  assert.equal(matches(file(), active), false);
  assert.equal(matches(active), false);
});

test("switching between browser and native sources never reuses the editor", () => {
  const browser = new File([], "day.md");
  const native = { workspaceId: 12, index: 0 };
  assert.equal(matches(browser, native), false);
  assert.equal(matches(native, browser), false);
});
