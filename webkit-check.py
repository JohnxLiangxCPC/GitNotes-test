"""Identify stale deletion failures in an ephemeral WebKit test build."""
from pathlib import Path
p=Path("android/editor/probe.js")
s=p.read_text()
a=s.index('      let rejected = false;',s.index('async function checkSize()'))
b=s.index('    }\n    report("both-refused")',a)
s=s[:a]+'''      const role = item.kind || "draft";
      let outcome = "returned";
      if (await readDraft(item) !== changed) return report("failed-replace-" + role);
      try { await removeDraft(item, reviews[index]); }
      catch (e) {
        const msg = String(e?.message ?? "");
        outcome = msg.startsWith("救援版本已變更") ? "stale" :
          msg.startsWith("其他視窗") ? "busy" :
          msg.startsWith("目前筆記") ? "tracked" :
          msg.startsWith("無法刪除") ? "write" :
          "other-" + String(e?.name ?? "unknown").toLowerCase().replace(/[^a-z]/g, "").slice(0, 32);
      }
      if (outcome !== "stale") {
        const found = (await listDrafts()).find(row => row.id === item.id);
        const body = !found ? "removed" : await readDraft(found) === changed ? "retained" : "different";
        return report(["failed", role, outcome, body, navigator.locks ? "locks" : "nolocks"].join("-"));
      }
''' + s[b:]
p.write_text(s)
