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
    // Only the history shortcuts are DOM events. The host dispatches cut and
    // paste through the native responder chain, and the page checks isTrusted.
    if (location.hash === "#clipboard" && (event === "cut" || event === "undone")) {
      const target = document.activeElement;
      if (!target?.isContentEditable) return send("failed-history-focus");
      target.dispatchEvent(new KeyboardEvent("keydown", {
        bubbles: true, cancelable: true, metaKey: true, shiftKey: event === "undone",
        key: event === "undone" ? "Z" : "z", code: "KeyZ", keyCode: 90,
      }));
    }
    if (event === "ready") setTimeout(() => insert("a"), 20);
    if (location.hash !== "#clipboard" && event === "saved-1") setTimeout(() => insert("b"), 20);
    if (retryQuota && event === "retry-ready") {
      setTimeout(() => {
        const button = document.activeElement;
        if (button?.textContent === "Retry test write") button.click();
        else send("failed-retry-focus");
      }, 20);
    }
  };
})();
