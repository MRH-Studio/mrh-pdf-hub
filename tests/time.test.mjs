import assert from "node:assert/strict";
import test from "node:test";
import { scheduleInstant, wallMinute } from "../web/assets/time.js";

test("IST midnight round-trips across the UTC date boundary", () => {
  const wall = "2026-12-28T00:00";
  const utc = scheduleInstant(wall, "Asia/Kolkata");
  assert.equal(utc, "2026-12-27T18:30:00.000Z");
  assert.equal(wallMinute(utc, "Asia/Kolkata"), wall);
  const original = "2026-12-27T18:30:59.123Z";
  assert.equal(scheduleInstant(wall, "Asia/Kolkata", original), original);
  assert.equal(scheduleInstant("", "Asia/Kolkata", original), null);
});

test("clock changes reject ambiguous or nonexistent new schedule times", () => {
  const zone = "America/New_York";
  assert.throws(() => scheduleInstant("2026-03-08T02:30", zone));
  assert.throws(() => scheduleInstant("2026-11-01T01:30", zone));
  assert.equal(scheduleInstant("2026-07-01T00:00", zone), "2026-07-01T04:00:00.000Z");
});
