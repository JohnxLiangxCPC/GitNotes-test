window.addEventListener("load", async () => {
  const dialog = document.querySelector("dialog");
  const result = document.querySelector("#result");
  document.querySelector("#enter").onclick = () => dialog.showModal();
  result.onclick = () => dialog.close();
  try {
    const invoke = window.__TAURI__.core.invoke;
    result.textContent = await invoke("ready", {
      value: document.querySelector("#status").textContent.trim()
    });
    await invoke("seen", { value: result.textContent });
  } catch (e) {
    result.textContent = String(e);
  }
});
