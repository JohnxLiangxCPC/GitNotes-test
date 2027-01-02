import assert from "node:assert/strict";
import test from "node:test";
import { fetchRecovery, pendingIdleDeadline } from "../src/fetchRecovery.ts";

const timeout = {
  failure: "傳輸中斷或逾時",
  manual: false,
  hidden: false,
  disconnected: false,
  now: 9000,
};
const stopped = {
  idle: false,
  resume: false,
  reason: undefined,
  reviewUpload: false,
};

test("an unchecked save retains its original fetch deadline without upload consent", () => {
  const pendingDeadline = pendingIdleDeadline(500, 100, 120);
  assert.equal(pendingDeadline, 120500);
  assert.equal(fetchRecovery({ ...timeout, pendingDeadline }).idle, true);
  for (const edit of [undefined, 500]) {
    const deadline = pendingIdleDeadline(edit, 500, 120);
    assert.equal(deadline, undefined);
    assert.deepEqual(
      fetchRecovery({ ...timeout, pendingDeadline: deadline }),
      stopped,
    );
  }
});

test("an early timeout preserves only an outstanding idle deadline", () => {
  const job = {
    ...timeout,
    pendingDeadline: pendingIdleDeadline(0, undefined, 30),
  };
  assert.deepEqual(fetchRecovery(job), { ...stopped, idle: true });
  for (const now of [30000, 30001]) {
    assert.deepEqual(fetchRecovery({ ...job, now }), stopped);
  }
  assert.deepEqual(fetchRecovery(timeout), stopped);
});

test("manual stops take priority over background and network events", () => {
  for (const failure of ["已取消傳輸", timeout.failure]) {
    const job = {
      ...timeout,
      failure,
      manual: true,
      hidden: true,
      disconnected: true,
      cancelReason: "background",
      pendingDeadline: 30000,
    };
    assert.deepEqual(fetchRecovery(job), stopped);
  }
});

test("a terminal HTTPS timeout sends the pending upload to manual review", () => {
  const upload = { ...timeout, upload: "https" };
  for (const pendingDeadline of [undefined, timeout.now, timeout.now - 1]) {
    assert.deepEqual(fetchRecovery({ ...upload, pendingDeadline }), {
      ...stopped,
      reviewUpload: true,
    });
  }
  for (const extra of [
    { pendingDeadline: timeout.now + 1 },
    { disconnected: true },
    { hidden: true },
  ]) {
    const result = fetchRecovery({ ...upload, ...extra });
    assert.equal(result.idle, true);
    assert.equal(result.reviewUpload, false);
  }
  assert.deepEqual(fetchRecovery({ ...timeout, upload: "ssh" }), stopped);
  for (const protocol of ["https", "ssh"]) {
    assert.deepEqual(
      fetchRecovery({
        ...timeout,
        upload: protocol,
        disconnected: true,
        manual: true,
      }),
      { ...stopped, reviewUpload: true },
    );
  }
});

test("lost connectivity and missed resumes have distinct schedules", () => {
  const disconnected = { ...timeout, disconnected: true };
  assert.deepEqual(fetchRecovery(disconnected), { ...stopped, idle: true });
  assert.deepEqual(fetchRecovery({ ...disconnected, hidden: true }), {
    ...stopped,
    idle: true,
    resume: true,
  });
  const cancelled = { ...timeout, failure: "已取消傳輸", cancelReason: "wifi" };
  assert.deepEqual(fetchRecovery(cancelled), {
    ...stopped,
    idle: true,
    reason: "wifi",
  });
});

test("an upcoming upload cannot override a login or trust failure", () => {
  for (const failure of [
    "需重新認證",
    "系統憑證無法使用",
    "SSH 主機金鑰已變更",
  ]) {
    const job = { ...timeout, failure, pendingDeadline: 30000, hidden: true };
    assert.deepEqual(fetchRecovery(job), stopped);
  }
});
