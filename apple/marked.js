// A synthetic input method drives WKWebView via the native responder. Check
// what the web editor and its persisted draft actually observe independently.
async function markedInput() {
  if ((await listDrafts()).length) throw Error();
  const file = parseText(initial);
  let saved = 0;
  const view = createEditor(container, () => tracker.schedule(), file.doc);
  const tracker = trackDraft(view, { name, ...file }, status => {
    if (status === "saved") saved++;
    else report("failed-write");
  }, () => report("failed-snapshot"));
  const source = () => file.bom + view.state.doc.sliceString(0, undefined, file.separator);
  const events = [];
  for (const type of ["compositionstart", "compositionupdate", "compositionend"]) {
    view.contentDOM.addEventListener(type, event => {
      if (!event.isTrusted) report("failed-untrusted-input");
      events.push([type, event.data]);
    }, true);
  }
  requestFocus();
  await until(() => view.hasFocus);
  view.dispatch({ selection: { anchor: view.state.doc.length } });
  await until(() => {
    const range = getSelection();
    return range.isCollapsed && range.anchorNode && view.contentDOM.contains(range.anchorNode) &&
      view.posAtDOM(range.anchorNode, range.anchorOffset) === view.state.doc.length;
  });
  const updates = text => events.some(([type, data]) => type === "compositionupdate" && data === text);
  report("begin-mark");
  await until(() => updates("zh"));
  report("replace-mark");
  await until(() => updates("中文"));
  report("commit-mark");
  await until(() => events.some(([type]) => type === "compositionend"));
  await until(() => source() === initial + "中文");
  if (events.filter(([type]) => type === "compositionstart").length !== 1 ||
      events.filter(([type]) => type === "compositionend").length !== 1) throw Error();
  const before = saved;
  report("append-emoji");
  const expected = initial + "中文📝";
  await until(() => source() === expected && saved > before);
  // A previous save can finish during the emoji insertion.
  for (let i = 0; i < 100; i++) {
    const { text } = await readOnlyDraft();
    if (text === expected && source() === expected) {
      report("saved-composition");
      return;
    }
    await new Promise(resolve => setTimeout(resolve, 50));
  }
  throw Error();
}
