import {
  checksumMismatch, createEditor, listDrafts, parseText, readDraft, removeDraft, trackDraft,
} from "./editor.js";

const report = (message) => console.log("fixture:" + message);
const container = document.querySelector("main");
const name = "fixture.md";

async function edit() {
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
  const tracker = trackDraft(view, { name, ...file }, (status) => {
    if (status !== "saved") return report("failed-storage");
    pending = false;
    report("saved-" + count);
  }, () => report("failed-snapshot"));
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

async function recover() {
  const drafts = await listDrafts();
  if (drafts.length !== 1) throw Error();
  const [draft] = drafts;
  if (draft.name !== name || !draft.revision || draft.bodyCrc32 === undefined) throw Error();
  const text = await readDraft(draft);
  if (draft.bytes !== new Blob([text]).size || checksumMismatch(draft, text)) throw Error();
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

(location.hash === "#edit" ? edit() : recover()).catch(() => report("failed-probe"));
