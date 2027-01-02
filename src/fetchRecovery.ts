export function pendingIdleDeadline(
  editedAt: number | undefined,
  checkedAt: number | undefined,
  seconds: number,
) {
  if (editedAt !== undefined && editedAt !== checkedAt)
    return editedAt + seconds * 1000;
}

// A foreground comparison can overlap a separate saved-note idle timer.
// Restore scheduling only. The next check still needs current authorization.
export function fetchRecovery(job: {
  failure: string;
  manual: boolean;
  cancelReason?: string;
  hidden: boolean;
  disconnected: boolean;
  pendingDeadline?: number;
  now: number;
}) {
  const reason =
    !job.manual && job.failure === "已取消傳輸" ? job.cancelReason : undefined;
  const timeout = !job.manual && job.failure === "傳輸中斷或逾時";
  // Native timeout can arrive before an automatic cancellation completes.
  const resume = job.hidden && (!!reason || timeout);
  const beforeIdle =
    job.pendingDeadline !== undefined && job.now < job.pendingDeadline;
  return {
    reason,
    resume,
    idle: !!reason || resume || (timeout && (job.disconnected || beforeIdle)),
  };
}
