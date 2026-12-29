import {createEditor, listDrafts, parseText, readDraft, trackDraft} from "./editor.js";

const name = "gn12cd34.md", before = "原文12cd34🌱", current = "新版12cd34🌱";
const report = value => console.log("fixture:" + value);

async function verify() {
  const main = document.querySelector("main");
  const file = {name, ...parseText(current)};
  const view = createEditor(main, () => report("failed-editor"), file.doc);
  if (location.hash === "#edit") {
    if ((await listDrafts()).length) throw Error();
    const tracker = trackDraft(view, file, () => {}, failed => { if (failed) report("failed-store"); });
    if (!await tracker.snapshot(before)) throw Error();
    tracker.dispose();
  }
  const records = await listDrafts();
  if (records.length !== 1 || records[0].kind !== "snapshot" || records[0].name !== name ||
      await readDraft(records[0]) !== before || view.state.doc.toString() !== current) throw Error();
  if (location.hash === "#edit") return report("saved-prior");
  if (location.hash !== "#recover") throw Error();
  // Standalone accessibility fixture, not a bundled product page.
  const dialog = document.createElement("dialog");
  dialog.setAttribute("aria-labelledby", "heading");
  dialog.innerHTML = `<header><strong id="heading">救援草稿與快照</strong>
      <button aria-label="關閉草稿">×</button></header>
    <section><h3 tabindex="-1"></h3><p></p><small>UTF-8 內容 · 16 位元組</small>
      <div><button>與目前筆記比較</button></div>
      <pre role="region" aria-label="救援版本原文" tabindex="0"></pre>
      <div><button>返回</button><button>另存救援副本</button><button>開啟為副本</button></div>
    </section>`;
  dialog.querySelector("h3").textContent = records[0].name;
  dialog.querySelector("p").textContent = "快照 · " + new Date(records[0].timestamp).toLocaleString();
  dialog.querySelector("pre").textContent = await readDraft(records[0]);
  document.body.append(dialog);
  dialog.showModal();
  dialog.querySelector("h3").focus();
  report("preview-ready");
}
verify().catch(() => report("failed-snapshot"));
