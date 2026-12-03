"""Link nguồn hỏng → hàng đợi web TẠM DỪNG ngay, ⏻ không tắt máy (03/12/2026).

Chạy từ gốc repo:  venv\\Scripts\\python.exe -m unittest myvoice/tests/test_dung_loi_link.py

Đêm 02→03/12/2026: ⏩ xếp 12 tập, 6 tập đầu xong, 6 link sau đều "啥都木有" (video đã xoá)
— mỗi tập lỗi trong 1 giây, hàng đợi coi là xong hết rồi ⏻ tắt máy lúc 07:13. Bài thử:
bước trả pause_codes thì việc đó hỏng, các việc sau GIỮ NGUYÊN chờ, hàng đợi tạm dừng có
lý do rõ, power._tick không đếm ngược; ▶ Tiếp là chạy lại như thường.
"""

import sys
import threading
import unittest
from unittest.mock import patch

from myvoice.web import jobs, power
from myvoice.web.jobs import Job, JobRunner, Step

# CHỐT AN TOÀN (05/11/2026): tiến trình chạy test KHÔNG BAO GIỜ được tắt máy / ngủ thật.
power.PowerWhenDone._shutdown_now = lambda *_a, **_k: (_ for _ in ()).throw(
    AssertionError("test không được phát lệnh tắt máy thật"))
power.PowerWhenDone._sleep_now = power.PowerWhenDone._shutdown_now


def _buoc(ma: int, pause_codes=()) -> Step:
    """Một bước là tiến trình Python con thoát đúng mã `ma`."""
    return Step(label=f"thoát {ma}", argv=[sys.executable, "-c", f"import sys; sys.exit({ma})"],
                pause_codes=tuple(pause_codes))


def _runner() -> JobRunner:
    # Không bật luồng worker: test gọi _run_job thẳng cho chạy đồng bộ.
    with patch.object(threading.Thread, "start"):
        return JobRunner()


class DungViLinkHongTests(unittest.TestCase):
    def setUp(self):
        p = patch.object(jobs, "log")
        p.start()
        self.addCleanup(p.stop)
        self.r = _runner()

    def _lay_viec(self) -> Job:
        with self.r._lock:
            return self.r._pending.popleft()

    def test_ma_pause_dung_hang_doi_va_giu_viec_sau(self):
        self.r.enqueue("⏩ Tập 216", [_buoc(76, pause_codes=(76,))])
        self.r.enqueue("⏩ Tập 217", [_buoc(76, pause_codes=(76,))])
        self.r.enqueue("⏩ Đóng app Bili23", [_buoc(0)])
        viec = self._lay_viec()
        self.r._run_job(viec)

        self.assertEqual(viec.status, "failed")
        self.assertIn("hàng đợi tạm dừng", viec.message)
        st = self.r.state()
        self.assertTrue(st["paused"])
        self.assertTrue(self.r.paused_by_error())
        # Hai việc sau còn nguyên trong hàng chờ — không bị chạy tiếp cho hỏng dây chuyền.
        self.assertEqual([j["title"] for j in st["pending"]], ["⏩ Tập 217", "⏩ Đóng app Bili23"])
        # Lý do nói rõ: thiếu gì, còn bao nhiêu việc, máy không tắt, làm gì tiếp.
        ly_do = st["pause_reason"]
        self.assertIn("Tập 216", ly_do)
        self.assertIn("2 việc sau chưa chạy", ly_do)
        self.assertIn("KHÔNG tắt", ly_do)
        self.assertIn("▶ Tiếp", ly_do)
        # Nhật ký hàng đợi cũng có nguyên câu đó.
        self.assertTrue(any(ly_do in str(c.args[0]) for c in jobs.log.call_args_list))

    def test_tiep_thi_xoa_ly_do_va_chay_lai(self):
        self.r.enqueue("⏩ Tập 216", [_buoc(76, pause_codes=(76,))])
        self.r._run_job(self._lay_viec())
        self.assertTrue(self.r.paused_by_error())
        self.r.resume()
        st = self.r.state()
        self.assertFalse(st["paused"])
        self.assertEqual(st["pause_reason"], "")
        self.assertFalse(self.r.paused_by_error())

    def test_dung_hang_doi_cung_xoa_ly_do(self):
        self.r.enqueue("⏩ Tập 216", [_buoc(76, pause_codes=(76,))])
        self.r._run_job(self._lay_viec())
        self.r.stop_all()
        self.assertFalse(self.r.paused_by_error())
        self.assertFalse(self.r.state()["paused"])

    def test_nguoi_dung_bam_tam_dung_khong_tinh_la_loi(self):
        self.r.pause()
        st = self.r.state()
        self.assertTrue(st["paused"])
        self.assertEqual(st["pause_reason"], "")
        self.assertFalse(self.r.paused_by_error())

    def test_ma_76_khong_khai_bao_pause_codes_thi_loi_thuong(self):
        self.r.enqueue("việc thường", [_buoc(76)])
        viec = self._lay_viec()
        self.r._run_job(viec)
        self.assertEqual(viec.status, "failed")
        self.assertFalse(self.r.state()["paused"])

    def test_pause_codes_thang_continue_on_fail(self):
        """Trong một ĐỢT nhiều tập (continue_on_fail) link hỏng vẫn phải dừng, không
        lướt sang tập sau."""
        b1 = _buoc(76, pause_codes=(76,))
        b1.continue_on_fail = True
        b2 = _buoc(0)
        self.r.enqueue("đợt", [b1, b2])
        viec = self._lay_viec()
        self.r._run_job(viec)
        self.assertEqual(viec.status, "failed")
        self.assertEqual(viec.step_index, 0)        # chưa chạm tới bước 2
        self.assertTrue(self.r.paused_by_error())


class PowerKhongTatKhiDungViLoiTests(unittest.TestCase):
    """power._tick với đồng hồ + hàng đợi giả, cùng khuôn tests/test_power.py."""

    def setUp(self):
        self.busy = False
        self.loi = False
        self.now = 1000.0
        for p in (patch.object(power.runner, "heavy_busy", side_effect=lambda: self.busy),
                  patch.object(power.runner, "paused_by_error", side_effect=lambda: self.loi),
                  patch.object(power.upload_runner, "heavy_busy", return_value=False),
                  patch.object(power.fb_runner, "heavy_busy", return_value=False),
                  patch.object(power.time, "monotonic", side_effect=lambda: self.now),
                  patch.object(power, "log")):
            p.start()
            self.addCleanup(p.stop)
        with patch.object(threading.Thread, "start"):
            self.w = power.PowerWhenDone()

    def test_dung_vi_loi_thi_khong_dem_nguoc(self):
        self.w.arm("shutdown")
        self.busy = True
        self.assertEqual(self.w._tick(), "")
        # Link hỏng: hàng đợi tạm dừng, không còn việc đang chạy → "rảnh" giả.
        self.busy, self.loi = False, True
        for _ in range(5):
            self.assertEqual(self.w._tick(), "")
            self.now += 600
        st = self.w.state()
        self.assertFalse(st["counting"])
        self.assertTrue(st["armed"])            # ô ⏻ vẫn bật, chỉ không đếm
        # Báo đúng MỘT lần, nói rõ không tắt máy.
        bao = [str(c.args[0]) for c in power.log.call_args_list if "KHÔNG tắt máy" in str(c.args[0])]
        self.assertEqual(len(bao), 1)

    def test_dang_dem_ma_gap_loi_thi_huy_dem(self):
        self.w.arm("shutdown")
        self.busy = True
        self.w._tick()
        self.busy = False
        self.w._tick()
        self.assertTrue(self.w.state()["counting"])
        self.loi = True
        self.now += power.SHUTDOWN_DELAY_MIN * 60 + 5
        self.assertEqual(self.w._tick(), "")     # hết giờ mà vẫn KHÔNG tắt
        self.assertFalse(self.w.state()["counting"])

    def test_sua_link_bam_tiep_xong_het_moi_tat(self):
        self.w.arm("shutdown")
        self.busy = True
        self.w._tick()
        self.busy, self.loi = False, True
        self.w._tick()
        # ▶ Tiếp: hàng đợi chạy lại rồi xong thật.
        self.loi, self.busy = False, True
        self.assertEqual(self.w._tick(), "")
        self.busy = False
        self.assertEqual(self.w._tick(), "")
        self.assertTrue(self.w.state()["counting"])
        self.now += power.SHUTDOWN_DELAY_MIN * 60 + 1
        self.assertEqual(self.w._tick(), "shutdown")


if __name__ == "__main__":
    unittest.main()
