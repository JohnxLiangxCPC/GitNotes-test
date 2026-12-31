// Cancellation and history only. Bound to the pinned public CodeMirror build.
function checkpoint() {
  const { doc, selection } = view.state;
  return {
    doc,
    selection,
    history: view.state.field(historyField),
    pending: "",
    observed: undefined,
  };
}
function matchesCandidate(
  before,
  current,
) {
  const { from, to } = before.selection.main;
  const { pending, doc } = before;
  return (
    pending.length > 0 &&
    current.length === doc.length - (to - from) + pending.length &&
    current.eq(doc.replace(from, to, Text.of([pending])))
  );
}
let replacement;
// Desktop WebKit can suppress the first key after compositionend to
// avoid treating a candidate confirmation as Enter. Only retry a missed
// Command-Z shortcut after the original text has been restored.
function historyAfterCancel(event) {
  if (
    event.defaultPrevented ||
    !event.cancelable ||
    event.isComposing ||
    event.keyCode === 229 ||
    !event.metaKey ||
    event.ctrlKey ||
    event.altKey ||
    event.key.toLowerCase() !== "z" ||
    view.compositionStarted ||
    !view.hasFocus
  )
    return;
  if (runScopeHandlers(view, event, "editor")) event.preventDefault();
}
const input = compositionTarget(view.contentDOM);
input.addEventListener(
  "compositionstart",
  () => {
    view.contentDOM.removeEventListener("keydown", historyAfterCancel);
    replacement =
      view.state.selection.ranges.length === 1 ? checkpoint() : undefined;
  },
  true,
);
view.contentDOM.addEventListener("compositionupdate", (event) => {
  if (!replacement || !event.data) return;
  const current = view.state.doc;
  if (
    !replacement.selection.main.empty &&
    matchesCandidate(replacement, current)
  )
    replacement.observed = current;
  replacement.pending = event.data;
});
input.addEventListener("compositionend", (event) => {
  const before = replacement;
  if (!before) return;
  if (event.data !== "") {
    replacement = undefined;
    return;
  }
  const restore = (afterFrame) => {
    if (replacement !== before) return;
    replacement = undefined;
    if (!view.dom.isConnected || view.compositionStarted) return;
    const { from, to } = before.selection.main;
    const current = view.state.doc;
    if (!current.eq(before.doc)) {
      const pending =
        from === to
          ? before.pending.length > 0 && current.length > before.doc.length
          : current === before.observed || matchesCandidate(before, current);
      if (!afterFrame && pending) {
        replacement = before;
        const cancel = () => {
          if (replacement === before) replacement = undefined;
        };
        view.contentDOM.addEventListener("beforeinput", cancel, true);
        const finish = () => {
          view.contentDOM.removeEventListener("beforeinput", cancel, true);
          if (finishCancellation !== finish) return;
          finishCancellation = undefined;
          restore(true);
        };
        finishCancellation = finish;
        requestAnimationFrame(finish);
        return;
      }
      if (
        from === to ||
        current.length !== before.doc.length - (to - from) ||
        !current.eq(before.doc.replace(from, to, Text.empty))
      )
        return;
      view.dispatch({
        changes: { from, insert: before.doc.slice(from, to) },
        selection: before.selection,
        userEvent: "input.type.compose",
      });
    }
    if (!view.state.doc.eq(before.doc)) return;
    view.contentDOM.addEventListener("keydown", historyAfterCancel, {once: true});
    const previous = before.history;
    if (view.state.field(historyField) === previous) return;
    view.dispatch({
      effects: restoreHistory.reconfigure(historyField.init(() => previous)),
    });
    view.dispatch({ effects: restoreHistory.reconfigure([]) });
  };
  queueMicrotask(() => restore(false));
});
