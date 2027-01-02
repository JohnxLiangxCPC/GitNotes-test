import assert from "node:assert/strict";
import test from "node:test";
import { CommitDraft } from "../src/commitDraft.ts";

const author = ["Test", "test@example.org"];
const message = "First line\n整理 🌱  ";
const blank = { identity: ["", ""], message: "" };

test("leaving the panel keeps an unfinished message and its author", () => {
  const draft = new CommitDraft();
  draft.current = { identity: author, message };
  draft.leavePanel();
  draft.leavePanel();
  assert.deepEqual(draft.current, { identity: author, message });
});

test("success clears the message, then leaving clears the author", () => {
  const draft = new CommitDraft();
  draft.current = { identity: author, message };
  draft.submitted();
  assert.deepEqual(draft.current, { identity: author, message: "" });
  draft.leavePanel();
  assert.deepEqual(draft.current, blank);
});

test("workspace drafts never share mutable fields", () => {
  const first = new CommitDraft();
  const second = new CommitDraft();
  first.current.identity[0] = "Test";
  assert.deepEqual(second.current, blank);
  first.leavePanel();
  assert.deepEqual(first.current, blank);
  first.current.message = message;
  assert.deepEqual(second.current, blank);
});
