import {createEditor, parseText, trackDraft, listDrafts, readDraft, checksumMismatch} from "./editor.js";

const raw = "\ufeff# 日記 🌱  \r\n" + "行末空白  \r\n".repeat(170) + "末行";
const report = label => console.log("event:" + label);
async function run() {
  const records = await listDrafts();
  const reopened = location.hash === "#reopen";
  if (records.length !== Number(reopened)) throw Error("count");
  const record = records[0];
  const body = reopened ? await readDraft(record) : raw;
  if (reopened && (body !== raw + "x" || checksumMismatch(record, body))) throw Error("reopen");
  const file = parseText(body);
  let tracker, writes = 0;
  const view = createEditor(document.querySelector("main"), () => tracker.schedule(), file.doc);
  const source = () => file.bom + view.state.doc.sliceString(0, undefined, file.separator);
  if (source() !== body) throw Error("bytes");
  if (reopened) return report("recovered");
  tracker = trackDraft(view, {name:"鍵盤.md", ...file}, state => {
    if (state !== "saved") return report("failed-save");
    if (++writes !== 1 || source() !== raw + "x") return report("failed-edit");
    report("typed");
  }, failed => { if (failed) report("failed-snapshot"); });
  view.dispatch({selection: {anchor: view.state.doc.length}, scrollIntoView: true});
  window.focusNote = () => { view.focus(); };
  window.measure = step => {
    const sel = view.state.selection.main;
    const caret = view.coordsAtPos(sel.head);
    const area = view.scrollDOM.getBoundingClientRect();
    const viewPort = window.visualViewport;
    const top = Math.max(area.top, viewPort.offsetTop);
    const bottom = Math.min(area.bottom, viewPort.offsetTop + viewPort.height);
    const visible = !!caret && caret.top >= top - 1 && caret.bottom <= bottom + 1 &&
      caret.left >= area.left - 1 && caret.right <= area.right + 1;
    const correct = sel.empty && sel.head === view.state.doc.length &&
      source() === raw + (step >= 3 ? "x" : "");
    console.log("metrics:" + JSON.stringify({step, visible, correct, focus:view.hasFocus,
      dpr: devicePixelRatio, height:innerHeight, top, bottom,
      caretTop:caret?.top, caretBottom:caret?.bottom, scroll:view.scrollDOM.scrollTop,
      layout:view.contentDOM.editContext ? "context" : "dom"}));
  };
  report("ready");
}
run().catch(e => report("failed-" + e.message.slice(0, 50)));
