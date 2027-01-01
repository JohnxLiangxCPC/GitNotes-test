"""Check native textarea geometry independently of editor code."""
import shutil

from playwright.sync_api import sync_playwright


with sync_playwright() as driver:
    executable = shutil.which("chromium")
    if not executable:
        raise RuntimeError("Runner Chromium is missing")
    with driver.chromium.launch(executable_path=executable) as browser:
        print("Chromium", browser.version)
        page = browser.new_page(viewport={"width": 320, "height": 480})
        page.set_content('<textarea style="width:240px;height:220px;font:20px/30px monospace"></textarea>')
        field = page.locator("textarea")
        field.fill("🌿" + "text " * 80)
        result = field.evaluate("""el => {
            el.setSelectionRange(42, 90, "backward");
            el.scrollTop = 0;
            const before = [el.selectionStart, el.selectionEnd, el.selectionDirection];
            function measure(offset) {
                const range = el.createValueRange(offset, offset);
                const rect = range.getBoundingClientRect();
                range.disconnect();
                if (rect.height <= 0) throw Error("Empty caret rectangle");
                return rect.top;
            }
            const first = measure(0), active = measure(el.selectionStart);
            el.style.height = "42px";
            el.scrollTop = 30;
            const delta = active - measure(el.selectionStart);
            const after = [el.selectionStart, el.selectionEnd, el.selectionDirection];
            return [before, after, active - first, el.scrollTop, delta];
        }""")
        before, after, wrap, scroll, delta = result
        if before != [42, 90, "backward"] or after != before:
            raise AssertionError(result)
        if wrap < 30 or scroll != 30 or abs(delta - scroll) > 1:
            raise AssertionError(result)
        print("Backward selection preserved. Wrapped and scrolled offsets:", wrap, delta)
