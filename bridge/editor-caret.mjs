import assert from "node:assert/strict";
import test from "node:test";
import { observeCaret } from "../src/editorCaret.ts";

function fixture() {
  let measure;
  let disconnected = false;
  const scrollDOM = {
    clientHeight: 336,
    clientTop: 1,
    scrollTop: 3000,
    getBoundingClientRect: () => ({ top: 27 }),
  };
  const view = {
    scrollDOM,
    hasFocus: true,
    state: { selection: { main: { empty: true, head: 172 } } },
    coordsAtPos(head) {
      assert.equal(head, 172);
      const bottom = 3359 - scrollDOM.scrollTop;
      return { top: bottom - 18, bottom };
    },
  };
  const original = globalThis.ResizeObserver;
  globalThis.ResizeObserver = class {
    constructor(callback) {
      measure = callback;
    }
    observe(element) {
      assert.equal(element, scrollDOM);
    }
    disconnect() {
      disconnected = true;
    }
  };
  try {
    const plugin = observeCaret(view);
    measure();
    return {
      view,
      resize(height) {
        scrollDOM.clientHeight = height;
        measure();
        return scrollDOM.scrollTop;
      },
      dispose() {
        plugin.destroy();
        assert.ok(disconnected);
      },
    };
  } finally {
    if (original) globalThis.ResizeObserver = original;
    else delete globalThis.ResizeObserver;
  }
}

test("keep the last line visible on keyboard open and rotation", () => {
  const { resize, dispose } = fixture();
  assert.equal(resize(77), 3258);
  assert.equal(resize(27), 3308);
  assert.equal(resize(19), 3313);
  assert.equal(resize(336), 3313);
  dispose();
});

test("do not follow a cursor the reader scrolled away from", () => {
  const { view, resize } = fixture();
  view.scrollDOM.scrollTop = 2800;
  assert.equal(resize(77), 2800);
  view.scrollDOM.scrollTop = 3400;
  assert.equal(resize(27), 3400);
});

test("leave visible, unfocused, selected and unmeasurable text alone", () => {
  const { view, resize } = fixture();
  assert.equal(resize(333), 3000);
  view.hasFocus = false;
  assert.equal(resize(320), 3000);
  view.hasFocus = true;
  assert.equal(resize(336), 3000);
  view.state.selection.main.empty = false;
  assert.equal(resize(77), 3000);
  view.state.selection.main.empty = true;
  view.coordsAtPos = () => null;
  assert.equal(resize(27), 3000);
  assert.equal(resize(0), 3000);
});
