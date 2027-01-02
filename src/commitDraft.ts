type Fields = { identity: [string, string]; message: string };

function empty(): Fields {
  return { identity: ["", ""], message: "" };
}

// One in-memory draft per active workspace handle.
export class CommitDraft {
  current = empty();

  submitted() {
    this.current = { ...this.current, message: "" };
  }

  leavePanel() {
    // Search removes the panel. Only keep an author with an unfinished message.
    if (!this.current.message) this.current = empty();
  }
}
