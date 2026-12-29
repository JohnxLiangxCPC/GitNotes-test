import type { EditorView } from "@codemirror/view";

// A keyboard or a shorter window can clip a stationary cursor without a
// selection change. Scroll only if the cursor was inside the previous height.
export function observeCaret(view: EditorView) {
  const scroller = view.scrollDOM;
  let previous = 0;
  const observer = new ResizeObserver(() => {
    const before = previous;
    const height = scroller.clientHeight;
    previous = height;
    if (!height || height >= before || !view.hasFocus) return;

    const selection = view.state.selection.main;
    if (!selection.empty) return;
    const caret = view.coordsAtPos(selection.head);
    if (!caret) return;
    const top = scroller.getBoundingClientRect().top + scroller.clientTop;
    const bottom = caret.bottom - top;
    if (caret.top < top - 1 || bottom > before + 1 || bottom <= height) return;

    // Keep a small gap, even in landscape, without pushing the top out.
    const gap = Math.min(4, Math.max(0, height - (caret.bottom - caret.top)));
    scroller.scrollTop += Math.ceil(bottom - height + gap);
  });
  observer.observe(scroller);
  return { destroy: () => observer.disconnect() };
}
