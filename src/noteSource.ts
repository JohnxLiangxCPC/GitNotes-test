export type NoteSource = File | { workspaceId: number; index: number };

// A filename may occur in multiple folders. Native indices only identify a
// note within their workspace, and browser files must be the same object.
export function matches(source: NoteSource, current?: NoteSource) {
  if (source instanceof File || current instanceof File)
    return current === source;
  return (
    current?.workspaceId === source.workspaceId &&
    current.index === source.index
  );
}
