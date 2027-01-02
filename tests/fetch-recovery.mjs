import assert from "node:assert/strict";
import test from "node:test";
import { fetchRecovery } from "../src/fetchRecovery.ts";

const timeout = {
  failure: "傳輸中斷或逾時",
  manual: false,
  hidden: false,
  disconnected: false,
  now: 9000,
};
const stopped = { idle: false, resume: false, reason: undefined };

test("an early timeout preserves only the outstanding upload deadline", () => {
  const job = { ...timeout, uploadDeadline: 30000 };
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
      uploadDeadline: 30000,
    };
    assert.deepEqual(fetchRecovery(job), stopped);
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
    idle: true,
    resume: false,
    reason: "wifi",
  });
});

test("an upcoming upload cannot override a login or trust failure", () => {
  for (const failure of [
    "需重新認證",
    "系統憑證無法使用",
    "SSH 主機金鑰已變更",
  ]) {
    const job = { ...timeout, failure, uploadDeadline: 30000, hidden: true };
    assert.deepEqual(fetchRecovery(job), stopped);
  }
});
