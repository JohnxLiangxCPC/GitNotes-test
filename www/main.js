const dialog = document.querySelector("dialog");
const result = document.querySelector("#result");
document.querySelector("#enter").onclick = async () => {
  result.textContent = await window.__TAURI__.core.invoke("ready", {
    value: document.querySelector("#status").textContent
  });
  dialog.showModal();
};
result.onclick = () => dialog.close();
