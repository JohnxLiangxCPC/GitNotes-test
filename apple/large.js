async function editLarge(size) {
  if ((await listDrafts()).length) throw Error();
  const row = "## 中文 e\u0301  \r\n\r\n- one\r\n  - two\r\n\r\n| a | b |\r\n|---|---|\r\n| 1 | 2 |\r\n\r\n";
  const tail = "\r\nend\t  ";
  const bytes = size - new Blob(["\ufeff", tail]).size;
  const width = new Blob([row]).size;
  const text = "\ufeff" + row.repeat(Math.floor(bytes / width)) + "x".repeat(bytes % width) + tail;
  if (new Blob([text]).size !== size) throw Error();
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
  report("opened");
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
