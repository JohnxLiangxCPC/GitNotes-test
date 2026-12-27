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
    if (location.hash !== "#clipboard" && event === "saved-1" && !location.hash.startsWith("#ime")) setTimeout(() => insert("b"), 20);
    if (retryQuota && event === "retry-ready") {
      setTimeout(() => {
        const button = document.activeElement;
        if (button?.textContent === "Retry test write") button.click();
        else send("failed-retry-focus");
      }, 20);
    }
  };
})();
