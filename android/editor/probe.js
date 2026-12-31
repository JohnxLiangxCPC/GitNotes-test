import {
  checksumMismatch, createEditor, listDrafts, mountMerge, parseText, readDraft, removeDraft, trackDraft,
} from "./editor.js";

// Android can pause a still-focused WebView before visibilitychange, even
// while the workspace is unloaded. Keep the native state for the page lifetime.
let paused = false;
const activity = new EventTarget();

function setPaused(value) {
  if (paused === value) return;
  paused = value;
  activity.dispatchEvent(new Event("change"));
}

window.addEventListener("gitnotes-android-pause", () => setPaused(true));
window.addEventListener("gitnotes-android-resume", () => setPaused(false));

function appHidden() {
  return paused || document.hidden;
}

function watchAppVisibility(check) {
  document.addEventListener("visibilitychange", check);
  activity.addEventListener("change", check);
  return () => {
    document.removeEventListener("visibilitychange", check);
    activity.removeEventListener("change", check);
  };
}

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

// Only the native host (or Chromium test driver) sends composition events.
// Use the WebView's native clipboard, not synthetic DOM clipboard events.
// Selection offsets refer to the editor's LF-normalized document.
async function editClipboard() {
  if ((await listDrafts()).length) throw Error();
  const file = parseText(initial);
  const view = createEditor(container, () => tracker.schedule(), file.doc);
  const source = () => file.bom + view.state.doc.sliceString(0, undefined, file.separator);
  let saves = 0;
  const tracker = trackDraft(view, { name, ...file }, (status) => {
    if (status !== "saved") report("failed-clipboard-save");
    else saves++;
  }, () => report("failed-snapshot"));
  let prior;
  async function checkpoint(index, expected) {
    await until(() => saves >= index);
    const next = await readOnlyDraft();
    if (saves !== index || next.text !== expected || source() !== expected ||
        (prior && (prior.id !== next.draft.id || prior.revision === next.draft.revision))) {
      throw Error();
    }
    prior = next.draft;
  }
  let cuts = 0;
  let pastes = 0;
  view.contentDOM.addEventListener("cut", (e) => { if (e.isTrusted) cuts++; }, true);
  view.contentDOM.addEventListener("paste", (e) => { if (e.isTrusted) pastes++; }, true);
  view.dispatch({ selection: { anchor: view.state.doc.length } });
  await until(() => { view.focus(); return view.hasFocus; });
  report("ready");
  const full = initial + "a";
  const part = full.slice(file.bom.length, full.indexOf("\t"));
  const rest = full.slice(full.indexOf("\t"));
  await checkpoint(1, full);
  const head = view.state.doc.toString().indexOf("\t");
  view.dispatch({ selection: { anchor: 0, head } });
  await until(() => view.hasFocus && !getSelection().isCollapsed);
  const range = view.state.selection.main;
  if (view.state.doc.sliceString(range.from, range.to, file.separator) !== part) throw Error();
  report("selected");
  report("saved-1");
  await checkpoint(2, file.bom + rest);
  if (cuts !== 1 || pastes) throw Error();
  report("cut");
  await checkpoint(3, full);
  report("undone");
  await checkpoint(4, file.bom + rest);
  view.dispatch({ selection: { anchor: view.state.doc.length } });
  await until(() => view.hasFocus && getSelection().isCollapsed);
  report("redone");
  await checkpoint(5, file.bom + rest + part);
  if (cuts !== 1 || pastes !== 1) throw Error();
  report("pasted");
}

async function editIme(mode) {
  if ((await listDrafts()).length) throw Error();
  const file = parseText(initial);
  let saves = 0;
  const view = createEditor(container, () => tracker.schedule(), file.doc);
  const source = () => file.bom + view.state.doc.sliceString(0, undefined, file.separator);
  const tracker = trackDraft(view, { name, ...file }, (status) => {
    if (status !== "saved" || view.compositionStarted) report("failed-ime-write");
    else saves++;
  }, () => report("failed-snapshot"));
  const input = view.contentDOM.editContext || view.contentDOM;
  let nativePaused = false;
  const visibility = [];
  let stopWatching;
  if (mode === "ime-home" || mode === "ime-resume-cancel") {
    if (appHidden()) return report("failed-initial-visibility");
    stopWatching = watchAppVisibility(() => {
      const hidden = appHidden();
      if (visibility.at(-1) !== hidden) visibility.push(hidden);
    });
    // Log the event order only. Never log text from the input connection.
    for (const event of ["compositionstart", "compositionend", "input"]) {
      input.addEventListener(event, () => console.log("input:" + event));
    }
    document.addEventListener("visibilitychange", () =>
      console.log(document.hidden ? "input:hidden" : "input:visible"));
    window.addEventListener("gitnotes-android-pause", () => {
      nativePaused = true;
      if (!appHidden() || visibility.at(-1) !== true) report("failed-pause-gate");
      console.log("input:pause");
    });
    window.addEventListener("gitnotes-android-resume", () => {
      nativePaused = false;
      if (appHidden() !== document.hidden) report("failed-resume-gate");
      console.log("input:resume");
    });
    window.addEventListener("blur", () => console.log("input:blur"));
    window.addEventListener("focus", () => console.log("input:focus"));
  }
  let starts = 0;
  let ends = 0;
  input.addEventListener("compositionstart", () => starts++);
  input.addEventListener("compositionend", () => ends++);
  await until(() => { view.focus(); return view.hasFocus; });
  view.dispatch({ selection: { anchor: view.state.doc.length } });
  await until(() => {
    const sel = getSelection();
    return document.hasFocus() && view.hasFocus && sel.isCollapsed && sel.focusNode &&
      view.contentDOM.contains(sel.focusNode) &&
      view.posAtDOM(sel.focusNode, sel.focusOffset) === view.state.doc.length;
  });
  report("ready");
  await until(() => saves === 1);
  const base = await readOnlyDraft();

  async function checkHistory(previous) {
    const steps = [[initial, "undone"], [base.text, "redone"],
                   [base.text + "b", "typed"], [base.text, "typed-undone"]];
    for (const [text, mark] of steps) {
      const before = saves;
      try {
        await until(() => source() === text);
      } catch {
        return report("failed-text-" + mark);
      }
      // The IME may start composing again after a shortcut or a typed key.
      await new Promise(resolve => setTimeout(resolve, 950));
      if (view.compositionStarted) {
        const held = await readOnlyDraft();
        if (saves !== before || source() !== text || held.text !== previous.text ||
            held.draft.id !== previous.draft.id || held.draft.revision !== previous.draft.revision)
          return report("failed-pending-" + mark);
        report("finish-" + mark);
      }
      try {
        await until(() => !view.compositionStarted && saves > before);
      } catch {
        return report((view.compositionStarted ? "failed-composing-" : "failed-save-") + mark);
      }
      const current = await readOnlyDraft();
      if (current.text !== text || current.draft.id !== base.draft.id ||
          current.draft.revision === previous.draft.revision || source() !== text)
        return report("failed-revision-" + mark);
      previous = current;
      report(mark);
    }
  }

  if (base.text !== initial + "a" || source() !== base.text) return report("failed-first-edit");
  const replace = mode === "ime-stop" || mode === "ime-cancel" ||
    mode === "ime-home" || mode === "ime-resume-cancel";
  if (replace) {
    view.dispatch({ selection: { anchor: 0, head: view.state.doc.length } });
    // Wait until the selection has reached the editable DOM before the
    // native host starts replacing it through the input connection.
    await until(() => view.hasFocus && !getSelection().isCollapsed);
    if (view.state.selection.main.to !== view.state.doc.length) throw Error();
    report("selected");
  }
  const prefix = replace ? file.bom : base.text;
  const focusEvents = [];
  if (mode === "ime-focus") {
    window.addEventListener("blur", () => focusEvents.push("blur"));
    window.addEventListener("focus", () => focusEvents.push("focus"));
  }
  report("saved-1");
  for (const [value, stage] of [["ni", "phonetic"], ["你", "candidate"]]) {
    await until(() => view.compositionStarted && source() === prefix + value);
    // Hold past the 650 ms debounce and also attempt a manual checkpoint.
    await new Promise((resolve) => setTimeout(resolve, 950));
    if (await tracker.flush()) throw Error();
    const held = await readOnlyDraft();
    if (starts !== 1 || ends || saves !== 1 || !view.compositionStarted ||
        source() !== prefix + value || held.text !== base.text ||
        held.draft.id !== base.draft.id || held.draft.revision !== base.draft.revision) throw Error();
    report("held-" + stage);
  }
  if (mode === "ime-stop") return; // The controller kills this process with the candidate active.
  if (mode === "ime-home" || mode === "ime-resume-cancel") {
    await until(() => document.hidden);
    let resumed = false;
    document.addEventListener("visibilitychange", () => { resumed = true; }, { once: true });
    report("hidden");
    const start = performance.now();
    await new Promise((resolve) => setTimeout(resolve, 1500));
    if (resumed || !document.hidden || performance.now() - start < 1400)
      return report("failed-hidden-interval");
    // Capture the durable state before asking for any more writes.
    const suspended = await readOnlyDraft();
    if (suspended.text !== base.text || suspended.draft.id !== base.draft.id ||
        suspended.draft.revision !== base.draft.revision)
      return report(suspended.text === prefix + "你" ?
        "failed-ended-candidate-saved" : "failed-suspended-revision");
    tracker.periodicSnapshot();
    if (await tracker.flush()) return report("failed-hidden-flush");
    const held = await readOnlyDraft();
    if (resumed || !document.hidden || saves !== 1 || held.text !== base.text ||
        held.draft.id !== base.draft.id || held.draft.revision !== base.draft.revision)
      return report("failed-hidden-revision");
    if (!nativePaused || !appHidden() || visibility.join() !== "true")
      return report("failed-background-gate");
    report("held-hidden");
    if (mode === "ime-home") return;
    await until(() => resumed && !nativePaused && !document.hidden && document.hasFocus() && view.hasFocus);
    stopWatching();
    if (appHidden() || visibility.join() !== "true,false") return report("failed-foreground-gate");
    if (ends) {
      // Android can finish instead of keeping a cancellable input session.
      // In this case explicitly undo the replacement after returning.
      if (ends !== 1 || starts !== 1 || view.compositionStarted || source() !== prefix + "你")
        return report("failed-ended-state");
      report("undo-replacement");
      await until(() => source() === base.text);
      if (!await tracker.flush()) throw Error();
      const original = await readOnlyDraft();
      if (original.draft.id !== base.draft.id || original.text !== base.text) throw Error();
      report("restored-original");
      return checkHistory(original);
    }
    // Let the foreground debounce expire before cancelling the same candidate.
    await new Promise((resolve) => setTimeout(resolve, 950));
    if (document.hidden || !document.hasFocus() || !view.hasFocus || ends || starts !== 1 ||
        !view.compositionStarted || source() !== prefix + "你" || await tracker.flush())
      return report("failed-resumed-composition");
    const current = await readOnlyDraft();
    if (saves !== 1 || current.text !== base.text || current.draft.id !== base.draft.id ||
        current.draft.revision !== base.draft.revision) return report("failed-resumed-revision");
    report("resumed-candidate");
  }
  if (mode === "ime-focus") {
    await until(() => window.nativeBlur);
    // Keep the native dialog open through a complete draft debounce.
    await new Promise((resolve) => setTimeout(resolve, 950));
    const blurred = !document.hasFocus();
    if (focusEvents.join() !== (blurred ? "blur" : "") || source() !== prefix + "你")
      return report("failed-dialog-state");
    const held = await readOnlyDraft();
    if (!ends && (!view.compositionStarted || saves !== 1 || held.text !== base.text ||
        held.draft.id !== base.draft.id || held.draft.revision !== base.draft.revision))
      return report("failed-dialog-write");
    report(blurred ? "dom-blurred" : "dom-retained");
    await until(() => window.nativeFocus && document.hasFocus() && view.hasFocus);
    if (focusEvents.join() !== (blurred ? "blur,focus" : "") || source() !== prefix + "你")
      return report("failed-resume-state");
    // Android may finish composition on its own when focus changes.
    report(ends ? "already-ended" : "finish-composition");
  }
  if (mode === "ime-cancel" || mode === "ime-resume-cancel") {
    await until(() => ends === 1 && !view.compositionStarted && source() === base.text);
    if (!await tracker.flush()) throw Error();
    const restored = await readOnlyDraft();
    const selection = view.state.selection.main;
    if (starts !== 1 || ends !== 1 || selection.from !== 0 || selection.to !== view.state.doc.length ||
        restored.draft.id !== base.draft.id || restored.text !== base.text) throw Error();
    report("restored-selection");
    if (mode === "ime-resume-cancel") await checkHistory(restored);
    return;
  }
  await until(() => !view.compositionStarted && saves === 2);
  const final = await readOnlyDraft();
  const suffix = mode === "ime-focus" ? "你" : "妳📝";
  if (starts !== 1 || ends !== 1 || final.text !== base.text + suffix ||
      source() !== final.text || final.draft.id !== base.draft.id ||
      final.draft.revision === base.draft.revision) throw Error();
  report("saved-2");
}

async function edit(quota) {
  if ((await listDrafts()).length) throw Error();
  const file = parseText(initial);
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
  await removeDraft(draft);
  if ((await listDrafts()).length) throw Error();
  await receipt(source);
}

async function receipt(source) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(source));
  const hex = Array.from(new Uint8Array(digest), (x) => x.toString(16).padStart(2, "0")).join("");
  report("recovered-" + new Blob([source]).size + "-" + hex);
}

const scope = "synthetic-conflict-v1";
const other = "synthetic-conflict-v2";
const initial = "\ufeff# 測試 📝  \r\n\r\n中文 e\u0301\t  \r\nend";

async function until(check) {
  const deadline = performance.now() + 10000;
  while (performance.now() < deadline) {
    const result = check();
    if (result) return result;
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
  throw Error();
}

async function storedMerge(expected) {
  const drafts = await listDrafts();
  const [draft] = drafts;
  if (drafts.length !== 1 || draft.mergeScope !== scope || !draft.revision ||
      draft.name !== "合併草稿-" + name || draft.mergeCrc32 === undefined ||
      draft.bytes !== new Blob([expected]).size || checksumMismatch(draft, expected) ||
      await readDraft(draft, scope) !== expected) throw Error();
  return draft;
}

// Keep a real conflicting transaction open without modifying a record.
// Opening it on a different connection lets the app queue reads as usual.
async function withBlockedReads(action) {
  const db = await new Promise((resolve, reject) => {
    const open = indexedDB.open("gitnotes-recovery");
    open.onsuccess = () => resolve(open.result);
    open.onerror = () => reject(open.error);
  });
  const tx = db.transaction(["notes", "contents"], "readwrite");
  const store = tx.objectStore("notes");
  let holding = true;
  let active = false;
  const deadline = performance.now() + 15000;
  const closed = new Promise((resolve) => {
    tx.oncomplete = () => resolve(!holding);
    tx.onabort = () => resolve(false);
  });
  function keepAlive() {
    store.count().onsuccess = () => {
      active = true;
      if (holding && performance.now() < deadline) keepAlive();
    };
  }
  try {
    keepAlive();
    await until(() => active);
    await action();
  } finally {
    holding = false;
    db.close();
    if (!(await closed)) throw Error();
  }
}

const button = (label) => Array.from(container.querySelectorAll("button"))
  .find((b) => !b.disabled && b.textContent.startsWith(label));
const click = async (label) => (await until(() => button(label))).click();

async function rescuePending(editor, last, expected, fault) {
  await until(() => container.textContent.includes("無法保存合併草稿"));
  if (!(await fault.rolledBack())) throw Error();
  fault.restore();
  const before = await storedMerge(initial + "a");
  if (last.id !== before.id || last.revision !== before.revision || editor.text() !== expected) throw Error();
  report("rollback-verified");
  editor.unmount();
  const reopened = mountMerge(container, scope, initial);
  const memory = "預覽未存合併草稿";
  const find = "尋找相符的合併草稿";
  const stop = "停止等待合併草稿";
  const field = await until(() => container.querySelector("textarea"));
  for (const part of ["list", "body"]) {
    if (part === "body") {
      await click(find);
      await until(() => button("預覽草稿"));
    }
    await withBlockedReads(async () => {
      await click(part === "list" ? find : "預覽草稿");
      await until(() => button(stop));
      if (button(memory)) throw Error();
      await click(stop);
      await click(memory);
      await until(() => container.querySelector("pre")?.textContent === expected);
      if (reopened.text() !== initial || field.value !== parseText(initial).doc || button(stop)) throw Error();
      report("stopped-" + part);
    });
    // A read queued after the blocked one must complete before checking for
    // late state changes. Give React an opportunity to render those changes.
    if (await readDraft(before, scope) !== initial + "a") throw Error();
    await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
    if (container.querySelector("pre")?.textContent !== expected ||
        (part === "list" && button("預覽草稿")) || reopened.text() !== initial) throw Error();
    report("retained-" + part);
  }
  await click("載入至合併編輯器");
  await click("確認載入草稿");
  await until(() => reopened.text() === expected && field.value === parseText(expected).doc &&
    document.activeElement === field && !container.querySelector("dialog[open]"));
  report("memory-loaded");
  await click("重試合併草稿");
  await until(() => !container.querySelector(".merge-alert"));
  const saved = await storedMerge(expected);
  if (saved.id !== before.id || saved.revision === before.revision) throw Error();
  report("saved-2");
}

async function interruptMerge(input, editor, base, expected) {
  let starts = 0, ends = 0, paused = false, resumed = false;
  input.addEventListener("compositionstart", () => starts++);
  input.addEventListener("compositionend", () => {
    ends++;
    console.log("input:compositionend");
  });
  window.addEventListener("gitnotes-android-pause", () => {
    paused = true;
    console.log("input:pause");
  });
  window.addEventListener("gitnotes-android-resume", () => { if (paused) resumed = true; });
  input.select();
  await until(() => document.activeElement === input && input.selectionStart === 0 &&
    input.selectionEnd === input.value.length && input.value === parseText(expected).doc);
  report("selected");
  report("saved-1");
  async function unchanged() {
    const draft = await storedMerge(expected);
    if (editor.text() !== expected || draft.id !== base.id || draft.revision !== base.revision)
      throw Error();
  }
  for (const [value, stage] of [["ni", "phonetic"], ["你", "candidate"]]) {
    await until(() => input.value === value && starts === 1);
    await new Promise((done) => setTimeout(done, 950));
    await unchanged();
    if (paused || document.hidden || ends || starts !== 1 || input.value !== value) throw Error();
    report("held-" + stage);
  }
  await until(() => document.hidden && paused);
  report("hidden");
  await new Promise((done) => setTimeout(done, 1500));
  await unchanged();
  if (resumed || !document.hidden || starts !== 1 || ends > 1) throw Error();
  report("held-hidden");
}

async function editMerge(blocked = false, ime = false) {
  if ((await listDrafts()).length) throw Error();
  const editor = mountMerge(container, scope, initial);
  const input = await until(() => container.querySelector("textarea"));
  input.focus();
  input.setSelectionRange(input.value.length, input.value.length);
  if (document.activeElement !== input) throw Error();
  report("ready");
  let last;
  let fault;
  for (const suffix of ["a", "ab"]) {
    const expected = initial + suffix;
    await until(() => editor.text() === expected);
    if (!ime) report("edited-" + suffix.length);
    if (fault) return rescuePending(editor, last, expected, fault);
    await until(() => container.textContent.includes("已保存至救援草稿"));
    const draft = await storedMerge(expected);
    if (ime) return interruptMerge(input, editor, draft, expected);
    if (last && (last.id !== draft.id || last.revision === draft.revision)) throw Error();
    last = draft;
    if (blocked) fault = rejectMetadata(draft.id, expected + "b");
    report("saved-" + suffix.length);
  }
}

async function resumeMerge(expected = initial + "ab") {
  const original = await storedMerge(expected);
  if (await readDraft(original, other).then(() => true, () => false)) throw Error();
  const stale = mountMerge(container, other, initial);
  await click("尋找相符的合併草稿");
  await until(() => container.textContent.includes("沒有相符的舊合併草稿"));
  if (stale.text() !== initial || button("預覽草稿")) throw Error();
  stale.unmount();
  report("scope-rejected");

  const editor = mountMerge(container, scope, initial);
  await click("尋找相符的合併草稿");
  await click("預覽草稿");
  const preview = await until(() => container.querySelector("pre"));
  if (preview.textContent !== expected || editor.text() !== initial) throw Error();
  report("previewed");
  const modal = () => container.querySelector("dialog[open]");
  await click("載入至合併編輯器");
  await until(modal);
  await click("取消載入");
  await until(() => !modal());
  if (editor.text() !== initial) throw Error();
  report("cancelled");
  await click("載入至合併編輯器");
  await until(modal);
  if (editor.text() !== initial) throw Error();
  await click("確認載入草稿");
  // The parent callback precedes React's commit of the textarea value.
  // A closed dialog alone cannot confirm that the user sees the loaded text.
  const body = parseText(expected).doc;
  await until(() => {
    const input = container.querySelector("textarea");
    return !modal() && editor.text() === expected && input?.value === body &&
      document.activeElement === input;
  });
  if (await readDraft(original, scope) !== expected) throw Error();
  report("loaded-and-retained");
  await receipt(editor.text());
}

// Compare WebView accessibility fields for an empty editor and one-line text.
// The host sees only labels from this fixed test form, never a hierarchy dump.
async function inspect() {
  const original = "\ufeff# gn12cd34  \r\n\r\nalpha\r\n\r\n{{未知}} e\u0301  ";
  const changed = original.replace("alpha", "bravo");
  const saved = (await listDrafts()).length ? await readOnlyDraft() : null;
  const file = parseText(saved ? saved.text : original);
  const bar = document.createElement("div");
  bar.innerHTML = '<button aria-label="Open">O</button><button>Restore</button>' +
    '<span>sample.md</span><span role="group" aria-label="state"><span role="status">Initial</span></span>';
  const preview = document.createElement("article");
  preview.hidden = true;
  container.before(bar, preview);
  const status = bar.querySelector("[role=status]");
  const view = createEditor(container, () => tracker.schedule(), file.doc);
  const source = () => file.bom + view.state.doc.sliceString(0, undefined, file.separator);
  const tracker = trackDraft(view, { name, ...file }, (event) => {
    status.textContent = event;
  }, () => report("failed-snapshot"));
  if (saved) {
    if (source() !== changed || saved.text !== changed) throw Error();
    status.textContent = "Restored";
    const restored = source();
    report("restored");
    document.addEventListener("keydown", event => {
      if (event.repeat || event.key.toLowerCase() !== "x") return;
      event.preventDefault();
      tracker.dispose();
      view.destroy();
      const short = parseText(restored.replaceAll("\r\n\r\n", "\r\n"));
      const control = createEditor(container, () => report("failed-control-edit"), short.doc);
      const compact = short.bom + control.state.doc.sliceString(0, undefined, short.separator);
      if (new Blob([compact]).size !== 40 || compact === restored) return report("failed-control");
      report("control");
      receipt(restored).catch(() => report("failed-digest"));
    }, true);
    return;
  }
  if (source() !== original) throw Error();
  async function step(key) {
    if (key === "a") {
      // Synthetic rendering to inspect accessibility, not a Markdown parser.
      preview.innerHTML = "<h1>gn12cd34</h1><p>alpha</p><p>{{未知}} e\u0301</p>";
      preview.hidden = false;
      container.hidden = true;
      report("preview");
    } else if (key === "c") {
      preview.hidden = true;
      container.hidden = false;
      view.requestMeasure();
      if (source() !== original || (await listDrafts()).length) throw Error();
      await receipt(source());
    } else if (key === "b") {
      const {from, to} = view.state.doc.line(3);
      view.focus();
      view.dispatch({ changes: { from, to, insert: "bravo" } });
      if (!(await tracker.flush()) || status.textContent !== "saved" || source() !== changed ||
          (await readOnlyDraft()).text !== changed) throw Error();
      report("saved");
    } else if (key === "d") {
      bar.querySelector("button").focus();
      if (source() !== changed) throw Error();
      await receipt(source());
    }
  }
  document.addEventListener("keydown", event => {
    event.preventDefault();
    if (!event.repeat) step(event.key.toLowerCase()).catch(() => report("failed-step"));
  }, true);
  report("loaded");
}

async function fieldActions(tag, end) {
  const field = document.createElement(tag === "textarea" ? "textarea" : "input");
  if (tag === "email") field.type = "email";
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Apply";
  container.replaceChildren(field, button);
  let starts = 0, ends = 0, inputs = 0, actions = 0;
  field.addEventListener("compositionstart", () => starts++);
  field.addEventListener("compositionend", () => ends++);
  field.addEventListener("input", event => {
    if (event.isTrusted && event.isComposing) inputs++;
  });
  button.onclick = () => {
    if (document.activeElement !== field) report("failed-action-focus");
    actions++;
  };
  field.focus();
  await until(() => document.activeElement === field);
  report("ready");
  await until(() => field.value === "a");
  report("field-focused");
  for (const [value, stage, count] of [
    ["ani", "phonetic-action", 1],
    ["a你", "candidate-action", 2],
    [end === "commit" ? "a妳📝" : "a", "ended-action", 3],
  ]) {
    await until(() => field.value === value && starts === 1 &&
      inputs >= Math.min(2, count) && ends === Number(count === 3));
    button.click();
    if (actions !== count || document.activeElement !== field || field.value !== value ||
        starts !== 1 || ends !== Number(count === 3)) throw Error();
    report(stage);
  }
}

// Use Android key combinations for history. Seed one edit, hide the
// original form and keep a separate field focused throughout the check.
async function hiddenHistory(tag, action) {
  const panel = document.createElement("form");
  const old = document.createElement(tag);
  const fresh = document.createElement("input");
  panel.append(old);
  container.replaceChildren(panel, fresh);
  // WebView 124 announces the command on the focused input, then edits
  // the hidden one. WebView 133 directly targets the hidden control.
  const edited = new WeakSet();
  const isField = field => field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement;
  let last, next;
  document.addEventListener("input", event => {
    if (!event.isTrusted || !(event instanceof InputEvent)) return;
    const field = event.target;
    if (!isField(field)) {
      last = undefined;
      return;
    }
    edited.add(field);
    if (last?.deref() !== field) last = new WeakRef(field);
    next = event.inputType === "historyUndo" ? "historyRedo" : "historyUndo";
  }, true);
  old.focus();
  await until(() => old === document.activeElement);
  if (!document.execCommand("insertText", false, "a") || old.value !== "a") throw Error();
  if (action === "redo" && (!document.execCommand("undo") || old.value !== "")) throw Error();
  const previous = old.value;
  panel.hidden = true;
  fresh.value = "new";
  fresh.focus();
  fresh.setSelectionRange(3, 3);
  if (!document.queryCommandEnabled(action)) return report("failed-unavailable");

  const events = [];
  document.addEventListener("beforeinput", event => {
    if (event.inputType !== "historyUndo" && event.inputType !== "historyRedo") return;
    const field = event.target;
    if (!isField(field)) return;
    if (field !== document.activeElement) {
      if (!field.getClientRects().length) event.preventDefault();
      return;
    }
    if (edited.has(field) || event.inputType !== next) return;
    const previous = last?.deref();
    if (previous?.isConnected && !previous.getClientRects().length) event.preventDefault();
  }, true);
  for (const type of ["beforeinput", "input"])
    document.addEventListener(type, event => events.push(event), true);

  const stages = [
    [action === "undo" ? 90 : 89, "new", action === "undo" ? "historyUndo" : "historyRedo", "blocked"],
    [66, "newb", "insertText", "typed"],
    [90, "new", "historyUndo", "undone"],
    [89, "newb", "historyRedo", "redone"],
  ];
  document.addEventListener("keyup", key => {
    if (key.keyCode === 17) return;
    const [code, text, type, stage] = stages.shift();
    const blocked = stage === "blocked";
    const trace = events.slice(0, 3).map(e =>
      (e.type === "beforeinput" ? "b" : "i") +
      (e.target === old ? "old" : e.target === fresh ? "new" : "other") +
      Number(e.defaultPrevented)).join("-");
    if (!key.isTrusted || key.keyCode !== code || old.value !== previous ||
        fresh !== document.activeElement || fresh.value !== text ||
        fresh.selectionStart !== text.length || fresh.selectionEnd !== text.length)
      return report(["failed-state", stage, key.keyCode, +key.isTrusted, +(old.value === previous),
        +(fresh === document.activeElement), +(fresh.value === text),
        fresh.selectionStart, fresh.selectionEnd, trace].join("-"));
    const retargeted = blocked && events[0]?.target === fresh;
    const target = blocked && !retargeted ? old : fresh;
    if (events.length !== (blocked ? 1 : 2) || events[0].type !== "beforeinput" ||
        events[0].defaultPrevented !== blocked || (!blocked && events[1].type !== "input") ||
        !events.every(e => e.isTrusted && e.target === target && e.inputType === type))
      return report(["failed-events", stage, events.length, trace].join("-"));
    events.length = 0;
    report(retargeted ? "blocked-retargeted" : stage);
  });
  report("ready");
}

async function dismissDialog(byEscape) {
  if ((await listDrafts()).length) throw Error();
  const prefix = "\ufeff" + "長行  \r\n".repeat(80);
  const tail = "末行📝  ";
  const file = parseText(prefix + tail);
  const view = createEditor(container, () => tracker.schedule(), file.doc);
  const tracker = trackDraft(view, { name, ...file }, status => {
    if (status !== "saved") report("failed-save");
  }, () => report("failed-snapshot"));
  view.dom.style.height = "210px";
  view.scrollDOM.style.overflow = "auto";
  const last = view.state.doc.line(81);
  view.dispatch({ selection: { anchor: last.from, head: last.to }, scrollIntoView: true });
  view.focus();
  await until(() => view.scrollDOM.scrollTop > 0 && view.hasFocus && getSelection().toString() === tail);

  const opener = document.createElement("button");
  const modal = document.createElement("dialog");
  const close = document.createElement("button");
  close.textContent = "Close";
  modal.append(close);
  container.append(opener, modal);
  opener.focus();
  modal.showModal();
  close.focus();
  await until(() => document.activeElement === close);
  const lastDoc = view.state.doc;
  const dismissed = new Promise(resolve => {
    const restore = event => {
      event.preventDefault();
      if (!event.isTrusted || event.type !== (byEscape ? "cancel" : "click")) return report("failed-dismiss");
      modal.close();
      view.focus();
      if (!view.hasFocus || getSelection().toString() !== tail) return report("failed-selection");
      report("restored-selection");
      resolve();
    };
    modal.addEventListener("cancel", restore);
    close.addEventListener("click", restore);
  });
  report("ready");
  await dismissed;
  await until(() => !view.state.doc.eq(lastDoc));
  const text = file.bom + view.state.doc.sliceString(0, undefined, file.separator);
  if (text !== prefix + "a" || !(await tracker.flush()) || (await readOnlyDraft()).text !== text) throw Error();
  report("saved-1");
}

async function editLarge(size) {
  if ((await listDrafts()).length) throw Error();
  const row = "## 中文 e\u0301  \r\n\r\n- one\r\n  - two\r\n\r\n| a | b |\r\n|---|---|\r\n| 1 | 2 |\r\n\r\n";
  const tail = "\r\nend\t  ";
  const bytes = size - new Blob(["\ufeff", tail]).size;
  const width = new Blob([row]).size;
  const text = "\ufeff" + row.repeat(Math.floor(bytes / width)) + "x".repeat(bytes % width) + tail;
  if (new Blob([text]).size !== size) throw Error();
  const start = performance.now();
  const file = parseText(text);
  const view = createEditor(container, () => tracker.schedule(), file.doc);
  const source = () => file.bom + view.state.doc.sliceString(0, undefined, file.separator);
  view.dom.style.height = "210px";
  view.scrollDOM.style.overflow = "auto";
  const tracker = trackDraft(view, { name, ...file }, status => {
    if (status !== "saved") report("failed-save");
  }, () => report("failed-snapshot"));
  const visible = pos => {
    const box = view.scrollDOM.getBoundingClientRect();
    const at = view.coordsAtPos(pos);
    return at && at.bottom > box.top && at.top < box.bottom;
  };
  await until(() => visible(0));
  report("opened-ms-" + Math.round(performance.now() - start));
  if (source() !== text) throw Error();
  const last = view.state.doc.line(view.state.doc.lines);
  if (last.text !== "end\t  ") throw Error();
  view.dispatch({ selection: { anchor: last.from }, scrollIntoView: true });
  await until(() => view.scrollDOM.scrollTop > 0 && visible(last.from));
  report("scrolled");
  view.dispatch({ changes: { from: last.from, to: last.from + 3, insert: "新增📝" } });
  const changed = text.slice(0, -6) + "新增📝\t  ";
  if (!(await tracker.flush()) || source() !== changed || (await readOnlyDraft()).text !== changed) throw Error();
  report("saved-large");
}

async function wrappedPreview() {
  document.documentElement.lang = "zh-Hant";
  const dialog = document.createElement("dialog");
  const entry = document.createElement("pre");
  entry.tabIndex = 0;
  entry.style.cssText = "font:24px/1.9 serif;width:254px;height:160px;overflow:auto";
  dialog.append(entry);
  container.replaceChildren(dialog);
  const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
  for (const length of [14000, 16384, 32762, 0]) {
    const wrapped = length !== 0;
    const text = "\ufeff欄位\r\n" + "x".repeat(length || 16384) + "\r\n末行\t📝";
    entry.style.whiteSpace = wrapped ? "pre-wrap" : "pre";
    entry.style.overflowWrap = wrapped ? "anywhere" : "normal";
    entry.style.fontKerning = wrapped ? "none" : "auto";
    entry.textContent = text;
    const start = performance.now();
    dialog.showModal();
    entry.scrollTo(0, 0);
    await frame();
    const dx = entry.scrollWidth - entry.clientWidth;
    const dy = entry.scrollHeight - entry.clientHeight;
    if (entry.clientWidth <= 0 || entry.clientHeight <= 0 ||
        (wrapped ? dx !== 0 || dy <= 0 : dx <= 0) ||
        getComputedStyle(entry).fontKerning !== entry.style.fontKerning) throw Error();
    entry.scrollTo(dx, dy);
    await frame();
    if (Math.abs(entry.scrollLeft - dx) > 1 || Math.abs(entry.scrollTop - dy) > 1 ||
        entry.textContent !== text) throw Error();
    report((wrapped ? "wrapped-" + length : "horizontal") + "-ms-" + Math.round(performance.now() - start));
    dialog.close();
  }
  report("previews-complete");
}

async function run() {
  const hidden = /^#hidden-(input|textarea)-(undo|redo)$/.exec(location.hash);
  if (hidden) return hiddenHistory(hidden[1], hidden[2]);
  const large = /^#large-(100000|1000000|10000000)$/.exec(location.hash);
  if (large) return editLarge(Number(large[1]));
  const field = /^#field-(input|textarea|email)-(commit|cancel)$/.exec(location.hash);
  if (field) return fieldActions(field[1], field[2]);
  switch (location.hash) {
    case "#dismiss-escape": return dismissDialog(true);
    case "#dismiss-button": return dismissDialog(false);
    case "#wrapped": return wrappedPreview();
    case "#inspect": return inspect();
    case "#clipboard": return editClipboard();
    case "#ime":
    case "#ime-focus":
    case "#ime-resume-cancel":
    case "#ime-home":
    case "#ime-cancel":
    case "#ime-stop": return editIme(location.hash.slice(1));
    case "#merge-ime-home": return editMerge(false, true);
    case "#resume-ime": return resumeMerge(initial + "a");
    case "#resume": return resumeMerge();
    case "#merge-stall": return editMerge(true);
    case "#merge": return editMerge();
    case "#recover": return recover();
    default: return edit(location.hash === "#quota");
  }
}

run().catch(() => report("failed-probe"));
