// A dialog's close event can arrive after it has reopened. Details toggles
// can also coalesce into a single "open" event. Observe only the containers
// that hide this form, so a nested help or certificate toggle keeps the login.
export function watchLoginScope(
  section: HTMLDetailsElement | null,
  clear: () => void,
) {
  if (!section) return;
  const observer = new MutationObserver((changes) => {
    const seen = new Set<Node>();
    for (const { target, oldValue } of changes) {
      // A second addition in this batch means the attribute was removed,
      // even if it is present again by the time the observer runs.
      if (
        (target instanceof HTMLElement && !target.hasAttribute("open")) ||
        (oldValue === null && seen.has(target))
      ) {
        clear();
        return;
      }
      seen.add(target);
    }
  });
  for (
    let node: Element | null = section;
    node;
    node = node.parentElement?.closest("details,dialog") ?? null
  ) {
    observer.observe(node, {
      attributeFilter: ["open"],
      attributeOldValue: true,
    });
  }
  return () => observer.disconnect();
}
