"""Detector under test. Check the dedicated emulator package and lock observations to its process ID."""
import re
import time
import xml.etree.ElementTree as ET

PACKAGE = "dev.gitnotes.test.editor"


def webview_nodes(output):
    # ADB adds a status line after the hierarchy. Never log the XML, which
    # can contain note text, account names or keyboard suggestions.
    document, end, _ = output.partition("</hierarchy>")
    if not end or "<!" in document:
        return []
    try:
        root = ET.fromstring(document + end)
    except ET.ParseError:
        return []
    if root.tag != "hierarchy":
        return []
    views = [node for node in root.iter("node") if node.get("package") == PACKAGE
             and node.get("class") == "android.webkit.WebView"]
    if not views:
        # A renderer failure keeps MainActivity in the foreground. Only the
        # native fallback, never note text in a WebView, can signal this state.
        for panel in root.iter("node"):
            if (panel.get("package") != PACKAGE or panel.get("class") != "android.widget.LinearLayout"
                    or panel.get("visible-to-user") == "false"):
                continue
            children = [node for node in panel if node.get("package") == PACKAGE
                        and node.get("visible-to-user") != "false" and node.get("enabled") == "true"]
            if (any(node.get("class") == "android.widget.TextView"
                    and node.get("text") == "編輯器已停止" for node in children)
                    and any(node.get("class") == "android.widget.Button"
                            and node.get("text") == "關閉 Git Notes" and node.get("clickable") == "true"
                            for node in children)):
                raise RuntimeError("WebView renderer stopped. Reopen Git Notes and check recovery drafts. "
                                   "Do not clear app data or uninstall")
        return []
    if any(view.get("visible-to-user") == "false" for view in views):
        return []
    # Android exposes both the native WebView and its virtual page root.
    # Accept only a single page, never combine siblings or wrapper controls.
    if len(views) == 2:
        wrapper, page = views
        if list(wrapper) != [page] or wrapper.get("enabled") != "true":
            return []
    elif len(views) == 1:
        page = views[0]
    else:
        return []
    if page.get("enabled") == "false":
        return []
    return views


def visible_bounds(node):
    if node.get("package") != PACKAGE or node.get("visible-to-user") == "false":
        return None
    bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds", ""))
    if bounds:
        x, y, right, bottom = map(int, bounds.groups())
        if right > x and bottom > y:
            return x, y, right, bottom
    return None


def snapshot_preview_visible(output, filename, prior):
    # Opening a draft and a snapshot produces the same editor status. Only
    # the preview distinguishes them, so check it before opening the copy.
    views = webview_nodes(output)
    if not views:
        return False
    dialogs = [node for node in views[-1].iter("node") if node.get("class") == "android.app.Dialog"]
    if len(dialogs) != 1 or not (frame := visible_bounds(dialogs[0])):
        return False
    labels, versions, actions = [], [], []
    for node in dialogs[0].iter("node"):
        kind = node.get("class")
        if kind == "android.widget.EditText" or node.get("visible-to-user") == "false":
            return False
        bounds = visible_bounds(node)
        if not bounds or node.get("enabled") != "true":
            continue
        values = {node.get("text"), node.get("content-desc")} - {None, ""}
        if kind == "android.widget.Button" and "開啟為副本" in values:
            if node.get("clickable") != "true":
                return False
            actions.append(bounds)
        elif kind in ("android.widget.TextView", "android.view.View"):
            for value in values:
                if "不符" in value or value.startswith(("草稿 · ", "合併草稿 · ", "找回時間 · ")):
                    return False
                if value.startswith("快照 · ") and value.removeprefix("快照 · ").strip():
                    versions.append(bounds)
                if value in (filename, prior):
                    labels.append((value, bounds))
    if len(actions) != 1 or len(versions) != 1 or [v for v, _ in labels] != [filename, prior]:
        return False
    rows = (labels[0][1], versions[0], labels[1][1], actions[0])
    return (all(frame[0] <= x < right <= frame[2] and frame[1] <= y < bottom <= frame[3]
                for x, y, right, bottom in rows)
            and all(previous[3] <= following[1] for previous, following in zip(rows, rows[1:])))


def observed_page(adb, pid):
    # The first accessibility connection can expose only the native WebView
    # before its virtual page is ready. Never retry conflicting or partial data.
    for attempt in range(3):
        xml = adb("shell", "-tt", "uiautomator", "dump", "/dev/tty", timeout=30)
        views = webview_nodes(xml)
        if (attempt == 2 or len(views) != 1 or len(views[0]) or not visible_bounds(views[0])
                or views[0].get("enabled") != "true"):
            return xml
        time.sleep(1)
        if process(adb) != pid:
            raise RuntimeError("Git Notes restarted while waiting for the accessible page")


def process(adb):
    return adb("shell", "pidof", PACKAGE)
