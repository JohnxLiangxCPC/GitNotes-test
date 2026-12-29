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
# Record only lock state, never note text or lock names. Keep the original
# rejection requirement even if the first check reports a busy owner.
s=s.replace('      if (outcome !== "stale") {','''      if (outcome === "busy" && navigator.locks) {
        const manager = navigator.locks;
        const key = "gitnotes.recovery." + item.id;
        const probe = name => manager.request(name, {ifAvailable:true}, lock => Boolean(lock));
        for (const delay of [0, 50, 500]) {
          if (delay) await new Promise(resolve => setTimeout(resolve, delay));
          const state = await manager.query();
          const held = state.held.filter(lock => lock.name === key).length;
          const pending = state.pending.filter(lock => lock.name === key).length;
          const control = await probe("fixture-free");
          const available = await probe(key);
          report(["diag", delay, held, pending, control, available].join("-"));
          if (available) {
            try { await removeDraft(item, reviews[index]); outcome = "returned"; }
            catch (e) {
              if (e.message.startsWith("救援版本已變更")) outcome = "stale";
            }
            if (outcome !== "busy") break;
          }
        }
      }
      if (outcome !== "stale") {''')
p.write_text(s)
p=Path("webview/run.py")
s=p.read_text().replace('    events = data["events"]','''    events = data["events"]
    diagnostics = [item for item in events if re.fullmatch(r"diag-[0-9]+-[0-9]+-[0-9]+-(true|false)-(true|false)", item)]
    if diagnostics:
        print("LOCK STATE delay, held, pending, free control, target", *diagnostics, flush=True)
        events = [item for item in events if item not in diagnostics]''')
p.write_text(s)
