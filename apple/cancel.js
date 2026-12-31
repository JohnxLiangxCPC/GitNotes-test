// Exercise a real WKWebView marked replacement. Only the history shortcuts
// are DOM key events. The responder supplies all text and the cancellation.
async function cancelMarkedInput() {
  if ((await listDrafts()).length) throw Error();
  const file = parseText(initial);
  const view = createEditor(container, () => tracker.schedule(), file.doc);
  let saved = 0;
  const tracker = trackDraft(view, { name, ...file }, status => {
    if (status === "saved") saved++;
    else report("failed-write");
  }, () => report("failed-snapshot"));
  const source = () => file.bom + view.state.doc.sliceString(0, undefined, file.separator);
  const stateCode = () => {
    const {doc, selection} = view.state;
    const current = source();
    const kind = current === initial ? "original" :
      doc.length === 0 ? "empty" : doc.toString() === "zh" ? "pending" : "other";
    return [kind, doc.length, selection.main.from, selection.main.to, +view.compositionStarted,
      +view.hasFocus, +getSelection().isCollapsed].join("-");
  };
  const stages = [];
  const checked = async (stage, test) => {
    try { await until(test); }
    catch (error) {
      report(["failed", stage, ...stages, stateCode()].join("-"));
      throw error;
    }
  };
  const events = [];
  for (const type of ["compositionstart", "compositionupdate", "compositionend"]) {
    view.contentDOM.addEventListener(type, event => {
      if (!event.isTrusted) report("untrusted-" + type);
      if (type !== "compositionupdate" && stages.length < 2) stages.push(stateCode());
      events.push([type, event.data]);
    }, true);
  }
  requestFocus();
  await until(() => view.hasFocus);
  view.dispatch({selection: {anchor: view.state.doc.length}});
  await checked("caret", () => {
    const r = getSelection();
    return view.hasFocus && r.isCollapsed && view.contentDOM.contains(r.anchorNode) &&
      view.posAtDOM(r.anchorNode, r.anchorOffset) === view.state.doc.length;
  });
  const expected = initial + "📝";
  report("append-emoji");
  await until(() => source() === expected);
  const history = redo => {
    if (!view.hasFocus) throw Error();
    view.contentDOM.dispatchEvent(new KeyboardEvent("keydown", {
      bubbles: true, cancelable: true, metaKey: true, shiftKey: redo,
      key: redo ? "Z" : "z", code: "KeyZ", keyCode: 90,
    }));
  };
  history(false);
  await until(() => source() === initial);
  report("undo-ok");
  view.dispatch({selection: {anchor: 0, head: view.state.doc.length}});
  await until(() => {
    const r = getSelection();
    return !r.isCollapsed && view.contentDOM.contains(r.anchorNode) && view.contentDOM.contains(r.focusNode) &&
      view.posAtDOM(r.anchorNode, r.anchorOffset) === 0 &&
      view.posAtDOM(r.focusNode, r.focusOffset) === view.state.doc.length;
  });
  report("begin-mark");
  await until(() => events.some(([type, value]) => type === "compositionupdate" && value === "zh"));
  await checked("candidate", () => view.state.doc.toString() === "zh");
  // Hold the next frame only while UIKit removes the marked text. Deliver
  // the shortcut after compositionend and before that frame can run.
  const frame = window.requestAnimationFrame;
  const pending = new Map();
  const cancel = window.cancelAnimationFrame;
  // CodeMirror treats negative animation frame IDs as unscheduled.
  let id = 0x40000000;
  window.requestAnimationFrame = cb => {
    pending.set(++id, cb);
    return id;
  };
  window.cancelAnimationFrame = key => {
    if (!pending.delete(key)) cancel.call(window, key);
  };
  try {
    report("cancel-mark");
    await until(() => events.some(([type]) => type === "compositionend"));
    if (events.filter(([type]) => type === "compositionstart").length !== 1 ||
        events.filter(([type]) => type === "compositionend").length !== 1 ||
        !events.some(([type, value]) => type === "compositionend" && value === "")) throw Error();
    report("empty-end");
    if (appKitHistory) {
      // AppKit can remove the candidate before the next frame. Require the
      // complete restored source here, then exercise the same immediate redo.
      if (view.compositionStarted || source() !== initial) {
        report("failed-appkit-" + stateCode());
        throw Error("Missing synchronous restoration");
      }
      report("restored-before-frame");
    } else if (!pending.size || view.state.doc.toString() !== "zh" || view.compositionStarted)
      throw Error("Missing deferred cancellation");
    history(true);
    if (source() !== expected) throw Error("Immediate redo failed");
    report("redo-before-frame");
  } finally {
    window.requestAnimationFrame = frame;
    window.cancelAnimationFrame = cancel;
    for (const cb of pending.values()) frame.call(window, cb);
  }
  await new Promise(resolve => requestAnimationFrame(resolve));
  if (source() !== expected) throw Error("Frame replaced redo");
  history(false);
  await checked("undo", () => source() === initial);
  report("undo-restored");
  const before = saved;
  history(true);
  await checked("redo", () => source() === expected);
  report("redo-ok");
  await until(() => saved > before);
  const {text} = await readOnlyDraft();
  if (source() !== expected || text !== expected) throw Error();
  report("saved-after-cancel");
}
