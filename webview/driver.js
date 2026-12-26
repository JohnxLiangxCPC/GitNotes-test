// Only the bundled fixture sends checkpoints. Inject text via WebKit's editing
// command, never by changing the editor's state or writing IndexedDB directly.
(() => {
  const send = (message) => window.webkit.messageHandlers.checkpoint.postMessage(message);
  addEventListener("error", () => send("failed-script"), true);
  addEventListener("unhandledrejection", () => send("failed-promise"));
  const insert = (text) => {
    const input = document.activeElement;
    if (!(input instanceof HTMLTextAreaElement || input?.isContentEditable)) {
      send("failed-focus");
      return;
    }
    if (!document.execCommand("insertText", false, text)) send("failed-insert");
  };
  console.log = (line) => {
    if (typeof line !== "string" || !line.startsWith("fixture:")) return;
    const event = line.slice("fixture:".length);
    send(event);
    if (event === "ready") setTimeout(() => insert("a"), 20);
    // Composition fixtures send their own input through the native host.
    if (event === "saved-1" && !location.hash.startsWith("#ime")) setTimeout(() => insert("b"), 20);
    if (retryQuota && event === "retry-ready") {
      setTimeout(() => {
        const button = document.activeElement;
        if (button?.textContent === "Retry test write") button.click();
        else send("failed-retry-focus");
      }, 20);
    }
  };
})();
// Disposable profile containing only the hard-coded IME test note. Log event
// names and state flags only. The subsequent process reports shutdown events.
(() => {
  const key = "ime-test-events";
  if (location.hash === "#recover") {
    const trace = localStorage.getItem(key);
    localStorage.removeItem(key);
    if (trace) window.chrome.webview.postMessage("trace-" + trace);
  }
  if (location.hash !== "#ime-stop") return;
  const log = [];
  const record = tag => {
    log.push(tag + (document.hidden ? "h" : "v") + (document.hasFocus() ? "f" : "b"));
    localStorage.setItem(key,log.slice(-20).join("-"));
  };
  const events = {compositionstart:"s",compositionend:"e",compositionupdate:"c",input:"i",visibilitychange:"v",blur:"b",pagehide:"p",focusout:"o",beforeunload:"x"};
  for (const [name, tag] of Object.entries(events)) {
    addEventListener(name, event => record(tag + (event.data === "你" ? "1" : "")), true);
  }
  const put = IDBObjectStore.prototype.put;
  IDBObjectStore.prototype.put = function(...args) {
    if (this.name === "contents") record("w");
    return put.apply(this,args);
  };
})();
