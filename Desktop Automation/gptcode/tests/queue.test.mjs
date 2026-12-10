import { test } from "node:test";
import assert from "node:assert/strict";
import { queueSkipReason, episodeKey, NO_VIDEO } from "../extension/model.js";

const video = "D:\\kịch_bản\\B129 - truyện\\[Full] Mimi audio Số 129 - Tên.mp4";
const ready = { id: "a", video, tieu_de: "Truyện Full Mimi audio Số 129", hashtag: "#MimiAudioSo129", gio_dang: "2026-10-11T08:00", trang_thai: "cho" };

test("a script without its video is skipped, whatever its status text says", () => {
  assert.equal(queueSkipReason({ ...ready, video: "", trang_thai: NO_VIDEO, thu_muc: "D:\\kịch_bản\\G134 - truyện" }), "chưa có video");
  assert.equal(queueSkipReason({ ...ready, video: "" }), "chưa có video");
  assert.equal(queueSkipReason({ ...ready, trang_thai: NO_VIDEO }), "chưa có video");
  assert.equal(queueSkipReason({ ...ready, video: "", trang_thai: NO_VIDEO }, { repost: true }), "chưa có video");
});
test("rows TikTok already lists or rows with a click receipt wait for an explicit repost", () => {
  const submissions = { [episodeKey(video)]: { state: "uncertain", video } };
  assert.equal(queueSkipReason(ready), "");
  assert.equal(queueSkipReason({ ...ready, trang_thai: "đã lên lịch", statusOrigin: "tiktok" }), "đã đăng / đã lên lịch trên TikTok");
  assert.equal(queueSkipReason({ ...ready, trang_thai: "done" }), "đã đăng / đã lên lịch trên TikTok");
  assert.match(queueSkipReason({ ...ready, trang_thai: "error" }, { submissions }), /lỗi lần trước/);
  assert.match(queueSkipReason({ ...ready, video: video.toUpperCase() }, { submissions }), /biên nhận/);
  assert.equal(queueSkipReason({ ...ready, trang_thai: "error" }, { submissions, repost: true }), "");
  assert.equal(queueSkipReason({ ...ready, trang_thai: "done" }, { repost: true }), "");
});
test("rows waiting, under review or stopped still run; a running row never runs twice", () => {
  for (const trang_thai of ["cho", "review", "stopped", "đã nạp"]) assert.equal(queueSkipReason({ ...ready, trang_thai }), "", trang_thai);
  assert.equal(queueSkipReason({ ...ready, trang_thai: "running" }), "đang chạy");
  assert.equal(queueSkipReason({ ...ready, trang_thai: "đang tải" }, { repost: true }), "đang chạy");
});

test("10/12/2026: rows marked lỗi, without a title or over 60 minutes are skipped even when ticked", () => {
  const skipped = queueSkipReason({ ...ready, trang_thai: "error", ghi_chu: "[Điền mô tả] Tiêu đề bị mất sau khi nhập hashtag" });
  assert.match(skipped, /^lỗi lần trước \(\[Điền mô tả\] Tiêu đề bị mất/);
  assert.match(skipped, /Cho phép đăng lại/);
  assert.equal(queueSkipReason({ ...ready, trang_thai: "lỗi lịch" }), queueSkipReason({ ...ready, trang_thai: "lỗi lịch" }));
  assert.match(queueSkipReason({ ...ready, trang_thai: "lỗi lịch" }), /lỗi lần trước/);
  // Cho phép đăng lại is the explicit retry
  assert.equal(queueSkipReason({ ...ready, trang_thai: "error" }, { repost: true }), "");
  assert.equal(queueSkipReason({ ...ready, tieu_de: "" }), "chưa có tiêu đề");
  assert.equal(queueSkipReason({ ...ready, tieu_de: "   " }, { repost: true }), "chưa có tiêu đề");
  const long = { ...ready, video: "D:\\kb\\J230 - x\\YOUTUBE.mp4", thoi_luong: { dai: 3605 } };
  assert.match(queueSkipReason(long), /quá 60 phút/);
  assert.match(queueSkipReason(long, { repost: true }), /quá 60 phút/);
  assert.equal(queueSkipReason({ ...long, thoi_luong: { dai: 3599 } }), "");
});
