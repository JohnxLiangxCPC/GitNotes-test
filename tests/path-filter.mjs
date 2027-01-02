import assert from "node:assert/strict";
import test from "node:test";
import { indexChanges } from "../src/pathFilter.ts";

test("search preserves original paths, order and status", () => {
  const rows = [
    ["notes/Café.md", "modified"],
    ["notes/Cafe\u0301.md", "deleted"],
    ["notes/Cafe.md", "added"],
  ];
  const search = indexChanges(rows);
  for (const query of [" CAFÉ ", "cafe\u0301.md", "NOTES/CAFÉ"]) {
    const hits = search(query);
    assert.equal(hits.length, 2);
    assert.equal(hits[0], rows[0]);
    assert.equal(hits[1], rows[1]);
  }
  assert.deepEqual(search("cafe"), [rows[2]]);
  assert.deepEqual(search("deleted"), []);
  assert.deepEqual(search("   "), rows);
});

test("repeated queries reuse keys scoped to a single status snapshot", () => {
  let reads = 0;
  const rows = Array.from({ length: 50000 }, (_, i) => {
    const row = ["report-" + i + ".md", "modified"];
    const name = row[0];
    Object.defineProperty(row, 0, {
      get() {
        reads++;
        return name;
      },
    });
    return row;
  });
  const search = indexChanges(rows);
  assert.equal(search("report-49999")[0], rows[49999]);
  assert.equal(search("report-49").length, 1111);
  assert.equal(search("missing").length, 0);
  assert.equal(reads, rows.length);
  const refreshed = indexChanges([["new.md", "added"]]);
  assert.equal(refreshed("report").length, 0);
  assert.equal(refreshed("NEW").length, 1);
});
