// Compare canonically equivalent names without changing display or file identity.
export function pathKey(path: string) {
  return path.normalize("NFC").toLowerCase();
}

// Keep one key per row. Equivalent spellings can identify distinct Git files.
export function indexChanges(changes: [string, string][]) {
  const keys = changes.map(([path]) => pathKey(path));
  return (query: string) => {
    const needle = pathKey(query.trim());
    return needle
      ? changes.filter((_, index) => keys[index].includes(needle))
      : changes;
  };
}
