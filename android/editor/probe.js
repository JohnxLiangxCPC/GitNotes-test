import {
  checksumMismatch, createEditor, listDrafts, parseText, readDraft, removeDraft, trackDraft,
} from "./editor.js";

const report = (message) => console.log("fixture:" + message);
const container = document.querySelector("main");
const name = "fixture.md";

// Fault injection is confined to the fixture. Queue the actual body write, then
// reject metadata in the same transaction. Only the production code can abort it.
function rejectMetadata(id, expected) {
  const original = IDBObjectStore.prototype.put;
  let tx;
  let outcome;
  let attempts = 0;
  IDBObjectStore.prototype.put = function(value, ...args) {
    if (this.transaction.db.name !== "gitnotes-recovery") {
      return original.call(this, value, ...args);
    }
    if (this.name === "contents" && args[0] === id && value === expected && !tx) {
      tx = this.transaction;
      // A request error may reach the tracker before our abort listener.
      outcome = new Promise((resolve) => {
        tx.addEventListener("abort", () => resolve(true), { once: true });
        tx.addEventListener("complete", () => resolve(false), { once: true });
      });
      const request = original.call(this, value, ...args);
      report("body-queued");
      return request;
    }
    if (this.name !== "notes" || value.id !== id || !tx || tx !== this.transaction) {
      report("failed-write-order");
      throw Error();
    }
    attempts++;
    report("quota-denied");
    throw new DOMException("Fixture metadata refused", "QuotaExceededError");
  };
  return {
    rolledBack: async () => (await outcome) && attempts === 1,
    restore: () => { IDBObjectStore.prototype.put = original; },
  };
}

async function edit(quota) {
  if ((await listDrafts()).length) throw Error();
  const file = parseText("\ufeff# 測試 📝  \r\n\r\n中文 e\u0301\t  \r\nend");
  let count = 0;
  let pending = false;
  const view = createEditor(container, () => {
    count++;
    pending = true;
    tracker.schedule();
    report("edited-" + count);
  }, file.doc);
  const source = () => file.bom + view.state.doc.sliceString(0, undefined, file.separator);
  const tracker = trackDraft(view, { name, ...file }, (status) => {
    onStatus(status).catch(() => report("failed-storage"));
  }, () => report("failed-snapshot"));
  let previous;
  let fault;
  let retrying = false;

  async function onStatus(status) {
    if (quota && count === 1 && status === "saved") {
      previous = await readOnlyDraft();
      if (previous.text !== source()) throw Error();
      fault = rejectMetadata(previous.draft.id, previous.text + "b");
    }
    if (quota && count === 2 && !retrying) {
      if (status !== "failed") throw Error();
      report("storage-failed");
      if (!(await fault.rolledBack())) throw Error();
      const { draft, text } = await readOnlyDraft();
      if (draft.id !== previous.draft.id || draft.revision !== previous.draft.revision ||
          text !== previous.text || source() !== text + "b") throw Error();
      report("rollback-verified");
      const button = document.createElement("button");
      button.textContent = "Retry test write";
      button.addEventListener("click", () => {
        retrying = true;
        fault.restore();
        report("retry");
        tracker.flush().then((ok) => {
          if (!ok) report("failed-retry");
        }).catch(() => report("failed-retry"));
      }, { once: true });
      document.body.append(button);
      button.focus();
      if (document.activeElement !== button) throw Error();
      report("retry-ready");
      return;
    }
    if (status !== "saved") throw Error();
    if (retrying) {
      const { draft, text } = await readOnlyDraft();
      if (draft.id !== previous.draft.id || draft.revision === previous.draft.revision ||
          text !== source() || text !== previous.text + "b") throw Error();
    }
    pending = false;
    report("saved-" + count);
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) report((pending ? "pending-" : "settled-") + count);
  });
  view.dispatch({ selection: { anchor: view.state.doc.length } });
  view.focus();
  for (let i = 0; i < 100 && !view.hasFocus; i++) {
    await new Promise((resolve) => setTimeout(resolve, 50));
    view.focus();
  }
  if (!view.hasFocus) throw Error();
  console.log(view.contentDOM.editContext ? "input:context" : "input:dom");
  for (const event of ["keydown", "beforeinput", "input"]) {
    view.contentDOM.addEventListener(event, () => console.log("input:" + event), true);
  }
  report("ready");
}

async function readOnlyDraft() {
  const drafts = await listDrafts();
  if (drafts.length !== 1) throw Error();
  const [draft] = drafts;
  if (draft.name !== name || !draft.revision || draft.bodyCrc32 === undefined) throw Error();
  const text = await readDraft(draft);
  if (draft.bytes !== new Blob([text]).size || checksumMismatch(draft, text)) throw Error();
  return { draft, text };
}

async function recover() {
  const { draft, text } = await readOnlyDraft();
  const { doc, bom, separator } = parseText(text);
  const view = createEditor(container, () => report("failed-reopen-edit"), doc);
  const source = bom + view.state.doc.sliceString(0, undefined, separator);
  if (source !== text || !container.querySelector(".cm-content")) throw Error();
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(source));
  const hex = Array.from(new Uint8Array(digest), (x) => x.toString(16).padStart(2, "0")).join("");
  await removeDraft(draft);
  if ((await listDrafts()).length) throw Error();
  report("recovered-" + draft.bytes + "-" + hex);
}

(location.hash === "#recover" ? recover() : edit(location.hash === "#quota"))
  .catch(() => report("failed-probe"));
