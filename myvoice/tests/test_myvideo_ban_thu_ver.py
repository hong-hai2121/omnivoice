"""🧪 Làm lại bản thử 3 phút giữ bản cũ thành v1, v2, v3… (14/12/2026).

User: "khi làm lại đoạn thử thì đoạn thử cũ không cần xoá đi mà đặt tên là v1 v2 v3 .. cho các
bản sau". Bản mới nhất luôn mang tên BAN_THU_XONG_x0.8.mp4 (▶ Xem / khung 🎛 tìm theo tên đó),
bản cũ đổi tên đúng lúc bản mới dựng xong ④.
"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "myvideo"))
import doan  # noqa: E402


class TestGiuBanThuCu(unittest.TestCase):
    def _dung(self, thu, noi_dung):
        """Giả ④ vừa dựng xong: ghi <gốc>_sub.mp4 rồi gọi don_vao_done như chay_doan."""
        base = thu / "video_thu3p_x0.8"
        (thu / "video_thu3p_x0.8_sub.mp4").write_text(noi_dung, encoding="utf-8")
        return doan.don_vao_done(base)

    def test_moi_lan_lam_lai_them_mot_ban_v(self):
        with tempfile.TemporaryDirectory() as d:
            thu = Path(d) / "phim" / doan.THU_TEN
            thu.mkdir(parents=True)
            moi = thu / "BAN_THU_XONG_x0.8.mp4"
            self.assertEqual(self._dung(thu, "lan1"), moi)
            self.assertEqual(sorted(p.name for p in thu.glob("BAN_THU_XONG*")), [moi.name])
            self._dung(thu, "lan2")
            self._dung(thu, "lan3")
            self.assertEqual(moi.read_text(encoding="utf-8"), "lan3")
            self.assertEqual((thu / "BAN_THU_XONG_x0.8_v1.mp4").read_text(encoding="utf-8"), "lan1")
            self.assertEqual((thu / "BAN_THU_XONG_x0.8_v2.mp4").read_text(encoding="utf-8"), "lan2")
            self.assertEqual(doan.thu_xong(thu / "video_thu3p_x0.8"), moi)   # bản mới nhất

    def test_so_v_tiep_theo_so_lon_nhat_va_tach_rieng_toc_do(self):
        with tempfile.TemporaryDirectory() as d:
            thu = Path(d)
            for ten in ("BAN_THU_XONG_x0.8_v1.mp4", "BAN_THU_XONG_x0.8_v4.mp4",
                        "BAN_THU_XONG_x0.7_v9.mp4", "BAN_THU_XONG_x0.8.mp4"):
                (thu / ten).write_text(ten, encoding="utf-8")
            cu = doan.giu_ban_thu_cu(thu / "BAN_THU_XONG_x0.8.mp4")
            self.assertEqual(cu.name, "BAN_THU_XONG_x0.8_v5.mp4")
            self.assertFalse((thu / "BAN_THU_XONG_x0.8.mp4").exists())
            self.assertIsNone(doan.giu_ban_thu_cu(thu / "BAN_THU_XONG_x0.8.mp4"))

    def test_dung_hong_khong_dong_ban_cu(self):
        with tempfile.TemporaryDirectory() as d:
            thu = Path(d)
            moi = thu / "BAN_THU_XONG_x0.8.mp4"
            moi.write_text("cu", encoding="utf-8")
            self.assertEqual(doan.don_vao_done(thu / "video_thu3p_x0.8"), moi)   # ④ không ra file
            self.assertEqual(moi.read_text(encoding="utf-8"), "cu")
            self.assertEqual(list(thu.glob("*_v*.mp4")), [])

    def test_xem_ban_thu_van_lay_ban_moi_nhat(self):
        from web import server as sv
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            thu = out / "phim" / doan.THU_TEN
            thu.mkdir(parents=True)
            old = sv.OUTPUT_DIR
            sv.OUTPUT_DIR = out
            try:
                self._dung(thu, "lan1")
                time.sleep(0.05)
                self._dung(thu, "lan2")
                os.utime(thu / "BAN_THU_XONG_x0.8_v1.mp4")   # bản cũ bị chạm sau vẫn không được chọn
                self.assertEqual(sv._ban_thu_xong("phim").name, "BAN_THU_XONG_x0.8.mp4")
            finally:
                sv.OUTPUT_DIR = old


if __name__ == "__main__":
    unittest.main()
