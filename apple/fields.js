// Keep focus in the native input client while activating a separate control.
async function fieldInput(mode) {
  const [, tag, end] = mode.split("-");
  const field = document.createElement(tag === "textarea" ? "textarea" : "input");
  if (tag === "email") field.type = "email";
  field.dataset.composingField = "";
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Apply";
  container.replaceChildren(field, button);

  let starts = 0, ends = 0, inputs = 0, actions = 0;
  const updates = [];
  for (const type of ["compositionstart", "compositionupdate", "compositionend", "input"]) {
    field.addEventListener(type, event => {
      if (!event.isTrusted) report("failed-untrusted-input");
      if (type === "compositionstart") starts++;
      if (type === "compositionupdate") updates.push(event.data);
      if (type === "compositionend") ends++;
      if (type === "input") inputs++;
    });
  }
  button.onclick = () => {
    if (document.activeElement !== field) report("failed-action-focus");
    actions++;
  };
  function activate(value, finished, checkpoint) {
    const before = actions;
    button.click();
    if (actions !== before + 1 || starts !== 1 || ends !== Number(finished) ||
        document.activeElement !== field || field.value !== value) throw Error();
    report(checkpoint);
  }
  requestFocus();
  await until(() => document.activeElement === field);
  report("begin-mark");
  await until(() => updates.includes("zh") && field.value === "zh" && inputs > 0);
  activate("zh", false, "action-phonetic");
  report("replace-mark");
  await until(() => updates.includes("中文") && field.value === "中文" && inputs > 1);
  activate("中文", false, "action-candidate");
  report(end + "-mark");
  const expected = end === "commit" ? "中文" : "";
  await until(() => ends === 1 && field.value === expected);
  activate(expected, true, "action-ended");
}
