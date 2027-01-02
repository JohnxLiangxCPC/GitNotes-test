// A foreground comparison can overlap a separate saved-note idle timer.
// Restore scheduling only. The next check still needs current authorization.
export function fetchRecovery(job: {
  failure: string;
  manual: boolean;
  cancelReason?: string;
  hidden: boolean;
  disconnected: boolean;
  uploadDeadline?: number;
  now: number;
}) {
  const reason =
    !job.manual && job.failure === "已取消傳輸" ? job.cancelReason : undefined;
  const timeout = !job.manual && job.failure === "傳輸中斷或逾時";
  // Native timeout can arrive before an automatic cancellation completes.
  const resume = job.hidden && (!!reason || timeout);
  const beforeUpload =
    job.uploadDeadline !== undefined && job.now < job.uploadDeadline;
  return {
    reason,
    resume,
    idle: !!reason || resume || (timeout && (job.disconnected || beforeUpload)),
  };
}
