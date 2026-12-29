import {checksumMismatch, createEditor, listDrafts, parseText, readDraft, trackDraft} from "./editor.js";

const send = message => (window.chrome?.webview || window.webkit.messageHandlers.checkpoint).postMessage(message);
const name = "離線 空格 #%.md";
const check = (state, label) => { if (!state) throw Error(label); };

async function run() {
  const [step, input] = location.hash.slice(1).split(":");
  const raw = new TextDecoder("utf-8", {fatal: true, ignoreBOM: true})
    .decode(Uint8Array.from(atob(input), c => c.charCodeAt(0)));
  const file = parseText(raw);
  let tracker;
  const view = createEditor(document.querySelector("main"), () => tracker.schedule(), file.doc);
  const text = () => file.bom + view.state.doc.sliceString(0, undefined, file.separator);
  check(text() === raw, "open");
  const rows = await listDrafts();
  check(rows.length === {save: 0, draft: 2, rescue: 3}[step], "count");
  const bodies = new Set();
  for (const row of rows) {
    const body = await readDraft(row);
    check(row.name === name && row.bytes === new Blob([body]).size &&
          !checksumMismatch(row, body), "integrity");
    if (row.kind === "snapshot") check(body === raw.replace("新版", "原文"), "snapshot");
    else bodies.add(body);
  }
  if (step !== "save") {
    check(rows.filter(row => row.kind === "snapshot").length === 1 && bodies.has(raw), "saved");
    if (step === "rescue") {
      const rescue = raw.replace("新版", "草稿");
      check(bodies.size === 2 && bodies.has(rescue), "recovery");
      for (const row of rows) {
        const body = await readDraft(row);
        if (body === rescue) return body;
      }
      throw Error("missing");
    }
  }

  let acknowledged = 0;
  tracker = trackDraft(view, {name, ...file}, state => {
    if (state === "saved") acknowledged++;
    else send("error:write");
  }, failed => { if (failed) send("error:snapshot"); });
  const from = view.state.doc.toString().indexOf(step === "save" ? "原文" : "新版");
  check(from >= 0, "selection");
  view.dispatch({selection: {anchor: from, head: from + 2}});
  view.focus();
  check(document.execCommand("insertText", false, step === "save" ? "新版" : "草稿"), "input");
  check(text() !== raw && await tracker.flush() && acknowledged === 1, "flush");
  if (step === "save") check(await tracker.snapshot(raw), "backup");
  return text();
}
run().then(text => send("ok:" + text)).catch(e => send("error:" + e.message.slice(0, 48)));
