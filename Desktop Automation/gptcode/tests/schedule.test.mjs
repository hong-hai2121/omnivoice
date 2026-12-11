import { test } from "node:test";
import assert from "node:assert/strict";
import { syncSchedule, slotsForCount } from "../extension/schedule.js";

const now = new Date("2026-09-29T16:00");
const row = (number, time = "") => ({
  id: String(number), video: `D:\\episodes\\A${number}\\[Full] video.mp4`,
  hashtag: `#MimiAudioSo${number}`, gio_dang: time, trang_thai: "cho",
});
const source = () => ({ khung_gio: "08:00, 20:00", muc: [row(118, "2026-09-30T08:00"), row(124, "2026-10-02T20:00")] });

test("restore JSON dates by folder and give every unposted episode, even an older number, the free slots from now", () => {
  const rows = [row(105), row(118), row(124), row(126), row(125)];
  rows[2].video = "D:/episodes/A124/short.mp4";
  const result = syncSchedule(rows, source(), now);
  assert.equal(result.restored, 2);
  assert.equal(result.anchor, "2026-10-02T20:00");
  assert.equal(rows[1].gio_dang, "2026-09-30T08:00");
  assert.equal(rows[2].gio_dang, "2026-10-02T20:00");
  // Gaps before the anchor are filled first: tonight, then the free slots of the next days.
  assert.equal(rows[0].gio_dang, "2026-09-29T20:00");
  assert.equal(rows[4].gio_dang, "2026-09-30T20:00");
  assert.equal(rows[3].gio_dang, "2026-10-01T08:00");
  assert.equal(syncSchedule(rows, source(), now).changed, 0);
});
test("a remade old episode and stale past plans move after the latest schedule; ready videos go first", () => {
  const later = new Date("2026-10-02T18:00");
  const rows = [row(113), row(117), row(119), row(125)];
  rows[0].video = ""; rows[2].video = "";
  rows[1].gio_dang = "2026-09-29T08:00"; rows[1].scheduleKind = "manual";
  const data = { khung_gio: "08:00, 20:00", muc: [row(124, "2026-10-02T20:00"), { ...row(119), gio_dang: "2026-09-30T20:00" }] };
  const result = syncSchedule(rows, data, later);
  assert.equal(result.anchor, "2026-10-02T20:00");
  assert.equal(result.restored, 0, "a past JSON plan is not restored");
  assert.deepEqual(rows.map(item => item.gio_dang), ["2026-10-04T08:00", "2026-10-03T08:00", "2026-10-04T20:00", "2026-10-03T20:00"]);
  rows[0].video = "D:\episodes\A113\[Full] video.mp4";
  syncSchedule(rows, data, later);
  assert.deepEqual(rows.map(item => item.gio_dang), ["2026-10-03T08:00", "2026-10-03T20:00", "2026-10-04T20:00", "2026-10-04T08:00"]);
  rows[1].trang_thai = "đã lên lịch";
  syncSchedule(rows, data, later);
  assert.equal(rows[1].gio_dang, "2026-10-03T20:00", "a posted row keeps its time and becomes the anchor");
  // The morning slot of the anchor's day is still free and is filled before later days.
  assert.deepEqual([rows[0], rows[3], rows[2]].map(item => item.gio_dang), ["2026-10-03T08:00", "2026-10-04T08:00", "2026-10-04T20:00"]);
});
test("use JSON slots even when the previous video is absent, starting with tonight's free slot", () => {
  const rows = [row(125)];
  syncSchedule(rows, source(), now);
  assert.equal(rows[0].gio_dang, "2026-09-29T20:00");
});
test("without any planned time the chosen slots start from now", () => {
  const rows = [row(125), row(126)];
  const result = syncSchedule(rows, { khung_gio: "08:00, 20:00", muc: [] }, now);
  assert.equal(result.anchor, "");
  assert.deepEqual(rows.map(item => item.gio_dang), ["2026-09-29T20:00", "2026-09-30T08:00"]);
  const none = syncSchedule([row(127)], { muc: [] }, now);
  assert.match(none.notes[0], /Chưa có khung giờ/);
});
test("JSON changes reflow generated schedules without overwriting manual times", () => {
  const rows = [row(124), row(125), row(126)];
  const data = source();
  syncSchedule(rows, data, now);
  assert.deepEqual(rows.map(item => item.gio_dang), ["2026-10-02T20:00", "2026-09-29T20:00", "2026-09-30T20:00"]);
  data.muc[1].gio_dang = "2026-10-04T20:00";
  syncSchedule(rows, data, now);
  assert.equal(rows[0].gio_dang, "2026-10-04T20:00");
  assert.equal(rows[1].gio_dang, "2026-09-29T20:00");
  rows[1].gio_dang = "2026-09-29T20:00"; rows[1].scheduleKind = "manual";
  rows[2].gio_dang = "2026-10-06T20:00"; rows[2].scheduleKind = "manual";
  rows.push(row(127));
  syncSchedule(rows, data, now);
  assert.equal(rows[2].gio_dang, "2026-10-06T20:00");
  assert.equal(rows[3].gio_dang, "2026-09-30T20:00", "the next free slot after the manual times is used");
});
test("preserve existing manual and reviewed dates", () => {
  const rows = [row(124, "2026-10-05T20:00"), row(125, "2026-10-06T08:00"), row(126)];
  rows[1].trang_thai = "review";
  rows[1].scheduleKind = "auto";
  syncSchedule(rows, source(), now);
  assert.equal(rows[0].gio_dang, "2026-10-05T20:00");
  assert.equal(rows[1].gio_dang, "2026-10-06T08:00");
  assert.equal(rows[2].gio_dang, "2026-09-29T20:00", "the free slot tonight is used before the planned days");
});
test("roll over year and skip times too near the present", () => {
  const rows = [row(125), row(126)];
  syncSchedule(rows, { khung_gio: "08:00, 20:00", muc: [row(124, "2026-12-31T20:00")] }, new Date("2027-01-01T07:50"));
  assert.equal(rows[0].gio_dang, "2027-01-01T20:00");
  assert.equal(rows[1].gio_dang, "2027-01-02T08:00");
});
test("do not invent slots, and videos beyond the 30-day horizon get no time", () => {
  const rows = [row(125)];
  assert.match(syncSchedule(rows, { muc: [] }, now).notes[0], /Chưa có khung giờ/);
  assert.equal(rows[0].gio_dang, "");
  const many = Array.from({ length: 32 }, (_, index) => row(125 + index));
  const result = syncSchedule(many, { khung_gio: "08:00", muc: [] }, now);
  assert.equal(many[0].gio_dang, "2026-09-30T08:00");
  assert.equal(many[29].gio_dang, "2026-10-29T08:00");
  assert.equal(many[30].gio_dang, "");
  assert.match(result.notes[0], /2 video chưa có chỗ trong 30 ngày/);
});
test("missing slots inherit anchor time and invalid dates are ignored", () => {
  const rows = [row(125)];
  syncSchedule(rows, { muc: [row(123, "2026-02-30T20:00"), row(124, "2026-10-02T08:00")] }, now);
  assert.equal(rows[0].gio_dang, "2026-09-30T08:00");
});
test("the panel's slot count spreads 2, 3, 5 or 7 daily times evenly over 08:00-22:00 and overrides the JSON slots", () => {
  assert.equal(slotsForCount(2), "08:00, 22:00");
  assert.equal(slotsForCount("3"), "08:00, 15:00, 22:00");
  assert.equal(slotsForCount(5), "08:00, 11:30, 15:00, 18:30, 22:00");
  assert.equal(slotsForCount(7), "08:00, 10:20, 12:40, 15:00, 17:20, 19:40, 22:00");
  assert.equal(slotsForCount("json"), "");
  assert.equal(slotsForCount(4), "");
  const rows = [row(125), row(126), row(127), row(128), row(129), row(130)];
  const result = syncSchedule(rows, source(), now, [], slotsForCount(5));
  assert.equal(result.slots, "08:00, 11:30, 15:00, 18:30, 22:00");
  assert.equal(result.slotsFrom, "panel");
  // Free slots from now (16:00) fill up today and tomorrow first; 118's 08:00 slot on 30/09 is taken.
  assert.deepEqual(rows.map(item => item.gio_dang), ["2026-09-29T18:30", "2026-09-29T22:00", "2026-09-30T11:30", "2026-09-30T15:00", "2026-09-30T18:30", "2026-09-30T22:00"]);
  // Going back to the JSON slots reflows the same rows onto 08:00 / 20:00.
  const back = syncSchedule(rows, source(), now);
  assert.equal(back.slotsFrom, "json");
  assert.deepEqual(rows.slice(0, 2).map(item => item.gio_dang), ["2026-09-29T20:00", "2026-09-30T20:00"]);
});
test("a manual time moves the generated slots after it without a duplicate", () => {
  const rows = [row(125), row(126)];
  syncSchedule(rows, source(), now);
  rows[1].gio_dang = rows[0].gio_dang;
  rows[1].scheduleKind = "manual";
  const result = syncSchedule(rows, source(), now);
  assert.equal(rows[1].gio_dang, "2026-09-29T20:00");
  assert.equal(rows[0].gio_dang, "2026-09-30T20:00");
  assert.equal(result.notes.length, 0);
});
