"""Exercise native directory enumeration with a small modal viewport."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout


def choose(browser, root, width):
    page = browser.new_page()
    try:
        page.set_default_timeout(5000)
        page.set_content("""
            <meta name="viewport" content="width=device-width,initial-scale=1">
            <input id="folder" type="file" hidden webkitdirectory>
            <dialog><button onclick="folder.click()">Choose folder</button></dialog>
            <script>
              window.paths = [];
              folder.onchange = () => {
                paths.push(...Array.from(folder.files, f => f.webkitRelativePath));
                folder.value = "";
              };
            </script>
        """)
        page.set_viewport_size({"width": width, "height": 640})
        page.locator("dialog").evaluate("dialog => dialog.showModal()")
        with page.expect_file_chooser() as chooser:
            page.get_by_role("button", name="Choose folder").click()
        chooser.value.set_files(root)
        page.wait_for_function("paths.length === 2")
        expected = [file.relative_to(root.parent).as_posix() for file in root.rglob("*.md")]
        if sorted(page.evaluate("paths")) != sorted(expected):
            raise AssertionError("Unexpected relative paths")
        print(width, "enumerated both files")
    finally:
        page.close()


with TemporaryDirectory() as tmp, sync_playwright() as driver:
    root = Path(tmp) / "docs"
    (root / "資料").mkdir(parents=True)
    (root / "資料/day 1.md").write_text("1")
    (root / "day 2.md").write_text("2")
    failed = []
    for mode, launch in [
        ("runner default", {"executable_path": shutil.which("chromium")}),
        ("bundled full", {"channel": "chromium"}),
    ]:
        with driver.chromium.launch(**launch) as browser:
            print(mode, browser.version)
            for width in [320, 360, 860]:
                try:
                    choose(browser, root, width)
                except PlaywrightTimeout as error:
                    failed.append((mode, width, str(error).splitlines()[0]))
    if failed:
        raise AssertionError(failed)
