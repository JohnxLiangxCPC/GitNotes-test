"""Exercise the login observer with real browser attribute mutations."""
from pathlib import Path
import subprocess
import sys

from playwright.sync_api import sync_playwright


source = Path(__file__).resolve().parents[1] / "src/watchLoginScope.ts"
module = subprocess.check_output(
    ["node", "-p", "require('node:module').stripTypeScriptTypes("
     "require('node:fs').readFileSync(process.argv[1], 'utf8'))", str(source)],
    text=True,
)
with sync_playwright() as playwright:
    options = {"executable_path": sys.argv[1]} if len(sys.argv) > 1 else {}
    with playwright.chromium.launch(**options) as browser:
        page = browser.new_page()
        page.set_content("""
            <dialog open><details open><summary>Panel</summary>
              <details id="settings"><summary>Settings</summary></details>
            </details></dialog>
        """)
        page.evaluate("""async source => {
            const url = URL.createObjectURL(new Blob([source], {type: "text/javascript"}));
            const {watchLoginScope} = await import(url);
            URL.revokeObjectURL(url);
            const settings = document.querySelector("#settings");
            let clears = 0;
            const stop = watchLoginScope(settings, () => { clears++; });
            settings.open = true;
            settings.insertAdjacentHTML("beforeend", "<details><summary>Help</summary></details>");
            const help = settings.querySelector("details");
            help.open = true;
            help.open = false;
            await Promise.resolve();
            if (clears) throw Error("First expansion or nested help cleared the login");

            for (const node of [settings, settings.parentElement, document.querySelector("dialog")]) {
                clears = 0;
                node.open = false;
                node.open = true;
                await Promise.resolve();
                if (clears !== 1) throw Error("Missed rapid reopen of " + node.outerHTML);
            }
            clears = 0;
            settings.open = false;
            await Promise.resolve();
            if (clears !== 1) throw Error("Missed ordinary close");
            stop();
            settings.open = true;
            settings.open = false;
            await Promise.resolve();
            if (clears !== 1) throw Error("Observer leaked after disposal");
        }""", module)
        print("Login scope passed for delayed controls, nested help, close, reopen and disposal")
