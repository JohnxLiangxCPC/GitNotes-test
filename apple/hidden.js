function protectHiddenField(event) {
  if (event.inputType !== "historyUndo" && event.inputType !== "historyRedo") return;
  const field = event.target;
  if ((field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement) &&
      field !== document.activeElement && !field.getClientRects().length)
    event.preventDefault();
}

// The host starts each scenario in a fresh WKWebView. Use its native editing
// commands and count a guard hit separately from an unavailable old command.
function hiddenHistory() {
  document.addEventListener("beforeinput", protectHiddenField, true);
  const [, kind, command] = location.hash.slice(1).split("-");
  const panel = document.createElement("div");
  const old = document.createElement(kind);
  const fresh = document.createElement("input");
  panel.append(old);
  document.body.append(panel, fresh);

  function edit(field, action, expected) {
    const data = field === old ? "old" : "!";
    const inputs = [];
    const record = event => inputs.push(event);
    document.addEventListener("input", record, true);
    const accepted = document.execCommand(action, false, action === "insertText" ? data : null);
    document.removeEventListener("input", record, true);
    const type = {insertText: "insertText", undo: "historyUndo", redo: "historyRedo"}[action];
    return accepted && inputs.length === 1 && inputs[0].isTrusted &&
      inputs[0].target === field && inputs[0].inputType === type &&
      field.value === expected && field === document.activeElement &&
      field.selectionStart === expected.length && field.selectionEnd === expected.length;
  }

  old.focus();
  if (!edit(old, "insertText", "old")) return "failed-insert";
  if (command === "redo" && !edit(old, "undo", "")) return "failed-initial-undo";
  const previous = old.value;
  panel.hidden = true;
  fresh.value = "new";
  fresh.focus();
  fresh.setSelectionRange(3, 3);
  if (command === "redo") {
    if (!edit(fresh, "insertText", "new!")) return "failed-new-edit";
    if (!edit(fresh, "undo", "new")) return "failed-new-undo";
    if (!edit(fresh, "redo", "new!")) return "failed-new-redo";
  }

  const events = [];
  for (const type of ["beforeinput", "input"])
    document.addEventListener(type, event => events.push(event), true);
  const available = document.queryCommandEnabled(command);
  const accepted = document.execCommand(command);
  const text = command === "undo" ? "new" : "new!";
  if (old.value !== previous || document.activeElement !== fresh || fresh.value !== text ||
      fresh.selectionStart !== text.length || fresh.selectionEnd !== text.length)
    return "failed-focus-or-text";
  if (!available && !accepted && !events.length) return "unavailable";
  const [event] = events;
  const type = command === "undo" ? "historyUndo" : "historyRedo";
  if (events.length !== 1 || event.type !== "beforeinput" || event.inputType !== type ||
      !event.isTrusted || event.target !== old || !event.defaultPrevented)
    return "failed-history-event";
  return "blocked";
}
