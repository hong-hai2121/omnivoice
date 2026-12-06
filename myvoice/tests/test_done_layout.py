# -*- coding: utf-8 -*-
"""Bố cục output mới của myvideo (05/12/2026).

User: "video done thì để riêng ra khỏi các file rác cho dễ tìm — 1 thư mục gốc có tất cả các
file của 1 video, cả video 3p, trong đó có file done".
    output/<tên>/DONE/<tên>_x0.8_sub.mp4       ← thành phẩm, một mình
    output/<tên>/thu3p/<tên>_thu3p.mp4 + <tên>_thu3p_x0.8.*    ← bản thử 3 phút
    output/<tên>/<tên>_x0.8.* …                ← đồ trung gian
Bố cục cũ vẫn đọc được; steps.don_layout dời sang bố cục mới lúc server khởi động."""
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
with patch.object(threading.Thread, "start", lambda self: None):
    from myvideo.web import chinhtruoc as ct, server as sv, steps as st
from myvideo import doan  # noqa: E402


def _tao(p: Path, noi_dung: bytes = b"x") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(noi_dung)
    return p


class DoanDoneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="done_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_la_thu(self):
        self.assertTrue(doan.la_thu("x/Phim_thu3p_x0.8"))
        self.assertTrue(doan.la_thu("Phim_thu60_x0.8"))
        self.assertFalse(doan.la_thu("x/Phim_x0.8"))
        self.assertFalse(doan.la_thu("Phim_thu3p_tap_x0.8"))

    def test_video_xong_done_truoc_cho_cu_sau(self):
        B = self.tmp / "Phim" / "Phim_x0.8"
        self.assertIsNone(doan.video_xong(B))
        cu = _tao(Path(f"{B}_sub.mp4"))
        self.assertEqual(doan.video_xong(B), cu)
        moi = _tao(B.parent / "DONE" / "Phim_x0.8_sub.mp4")
        self.assertEqual(doan.video_xong(B), moi)
        self.assertIsNone(doan.video_xong(B, "_doc.mp4"))

    def test_don_vao_done(self):
        B = self.tmp / "Phim" / "Phim_x0.8"
        _tao(Path(f"{B}_sub.mp4"), b"video")
        ra = doan.don_vao_done(B)
        self.assertEqual(ra, B.parent / "DONE" / "Phim_x0.8_sub.mp4")
        self.assertTrue(ra.is_file())
        self.assertFalse(Path(f"{B}_sub.mp4").exists())
        self.assertEqual(ra.read_bytes(), b"video")
        # Dựng lại → bản mới đè bản trong DONE.
        _tao(Path(f"{B}_sub.mp4"), b"moi")
        self.assertEqual(doan.don_vao_done(B).read_bytes(), b"moi")
        # Chưa có gì thì None; bản thử để nguyên chỗ.
        self.assertIsNone(doan.don_vao_done(self.tmp / "K" / "K_x0.8"))
        # 06/12/2026 (user): bản thử không vào DONE/ nhưng đổi sang tên riêng BAN_THU_XONG_x0.8.mp4
        # cùng thư mục thu3p/ cho dễ nhận giữa đống file trung gian; tên cũ _sub.mp4 vẫn tìm được.
        T = self.tmp / "Phim" / "thu3p" / "Phim_thu3p_x0.8"
        t = _tao(Path(f"{T}_sub.mp4"), b"thu")
        xong = T.parent / "BAN_THU_XONG_x0.8.mp4"
        self.assertEqual(doan.ten_thu_xong(T), "BAN_THU_XONG_x0.8.mp4")
        self.assertEqual(doan.don_vao_done(T), xong)
        self.assertFalse(t.exists())
        self.assertEqual(xong.read_bytes(), b"thu")
        self.assertEqual(doan.thu_xong(T), xong)
        self.assertEqual(doan.don_vao_done(T), xong)                 # gọi lại khi đã đổi tên: trả bản đã có
        self.assertFalse((T.parent / "DONE").exists())
        xong.unlink()
        self.assertIsNone(doan.thu_xong(T))
        _tao(Path(f"{T}_sub.mp4"))
        self.assertEqual(doan.thu_xong(T), Path(f"{T}_sub.mp4"))      # bản thử dựng trước 06/12 vẫn nhận


class StepsLayoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="lay_"))
        self.out = self.tmp / "output"
        self.out.mkdir()
        self._va = [patch.object(st, "OUTPUT_DIR", self.out), patch.object(sv, "OUTPUT_DIR", self.out)]
        for p in self._va:
            p.start()

    def tearDown(self):
        for p in self._va:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_base_for_clip_thu_nam_trong_thu_muc_video(self):
        self.assertEqual(st.base_for(str(self.out / "Phim A_thu3p.mp4"), "0.8"),
                         self.out / "Phim A" / "thu3p" / "Phim A_thu3p_x0.8")
        self.assertEqual(st.base_for(str(self.out / "Phim A" / "thu3p" / "Phim A_thu3p.mp4"), "0.8"),
                         self.out / "Phim A" / "thu3p" / "Phim A_thu3p_x0.8")
        # Dán đường dẫn một file kết quả nằm trong thu3p/ → giữ đúng chỗ đó.
        f = _tao(self.out / "Phim A" / "thu3p" / "Phim A_thu3p_x0.8_vi.srt")
        self.assertEqual(st.base_for(str(f), "0.8"), self.out / "Phim A" / "thu3p" / "Phim A_thu3p_x0.8")
        # Gõ tên trần của bản thử: thu3p/ đã có → vào đó.
        self.assertEqual(st.base_for("Phim A_thu3p_x0.8.mp4", "0.8"),
                         self.out / "Phim A" / "thu3p" / "Phim A_thu3p_x0.8")
        # Video thật vẫn như cũ.
        self.assertEqual(st.base_for(str(self.tmp / "Phim A.mp4"), "0.8"), self.out / "Phim A" / "Phim A_x0.8")

    def test_is_base_ba_cap_chi_cho_thu3p(self):
        self.assertTrue(st.is_base("Phim A/Phim A_x0.8"))
        self.assertTrue(st.is_base("Phim A/thu3p/Phim A_thu3p_x0.8"))
        self.assertFalse(st.is_base("a/b/c_x0.8"))
        self.assertFalse(st.is_base("a/b/c/d_x0.8"))

    def _dung_video(self, ten="Phim A", toc="0.8"):
        d = self.out / ten
        B = d / f"{ten}_x{toc}"
        for duoi in (".mp4", ".srt", "_vi.srt", "_vi_audio.wav", "_vi_sapxep.srt"):
            _tao(Path(f"{B}{duoi}"))
        _tao(d / "DONE" / f"{ten}_x{toc}_sub.mp4")
        _tao(d / "thu3p" / f"{ten}_thu3p.mp4")
        for duoi in (".mp4", "_vi_audio.wav", "_vi_sapxep.srt", "_sub.mp4"):
            _tao(d / "thu3p" / f"{ten}_thu3p_x{toc}{duoi}")
        return B

    def test_scan_rows_thay_done_va_thu3p(self):
        self._dung_video()
        rows = {r["base"]: r for r in st.scan_rows(thaytieng=True)}
        self.assertEqual(set(rows), {"Phim A/Phim A_x0.8", "Phim A/thu3p/Phim A_thu3p_x0.8"})
        self.assertTrue(rows["Phim A/Phim A_x0.8"]["sub"])          # thành phẩm nằm DONE/
        self.assertTrue(rows["Phim A/thu3p/Phim A_thu3p_x0.8"]["sub"])
        self.assertFalse(rows["Phim A/Phim A_x0.8"]["chi_doan"])
        # Chỉ còn DONE/ (đồ trung gian đã dọn) vẫn ra hàng.
        for f in (self.out / "Phim A").glob("Phim A_x0.8*"):
            f.unlink()
        rows = {r["base"]: r for r in st.scan_rows(thaytieng=True)}
        self.assertIn("Phim A/Phim A_x0.8", rows)
        self.assertTrue(rows["Phim A/Phim A_x0.8"]["sub"])

    def test_files_of_gom_done_va_thu3p(self):
        B = self._dung_video()
        # Tất cả thuộc gốc này → cả thư mục video (kể cả DONE/ và thu3p/).
        self.assertEqual(st.files_of("Phim A/Phim A_x0.8"), [self.out / "Phim A"])
        # Có thêm tốc độ khác → chỉ lấy đúng file của gốc này, kể cả bản trong DONE/.
        _tao(self.out / "Phim A" / "Phim A_x0.7.mp4")
        _tao(self.out / "Phim A" / "DONE" / "Phim A_x0.7_sub.mp4")
        ds = st.files_of("Phim A/Phim A_x0.8")
        self.assertIn(self.out / "Phim A" / "DONE" / "Phim A_x0.8_sub.mp4", ds)
        self.assertNotIn(self.out / "Phim A" / "DONE" / "Phim A_x0.7_sub.mp4", ds)
        self.assertNotIn(self.out / "Phim A" / "Phim A_x0.7.mp4", ds)
        self.assertNotIn(self.out / "Phim A", ds)
        self.assertEqual(len([p for p in ds if p.name.startswith("Phim A_x0.8")]), 6)
        # Gốc bản thử: file của tốc độ đó trong thu3p/ (clip gốc 3 phút dùng chung mọi tốc độ nên
        # không lấy — hàng "chỉ có bản thử" dọn trọn thu3p/ qua /xoa-thu → _tep_thu_ten).
        dt = st.files_of("Phim A/thu3p/Phim A_thu3p_x0.8")
        self.assertEqual(len(dt), 4)
        self.assertTrue(all(q.name.startswith("Phim A_thu3p_x0.8") for q in dt))

    def test_server_video_xong_ban_thu_tep_thu(self):
        self._dung_video()
        self.assertEqual(sv._video_xong("Phim A/Phim A_x0.8"),
                         self.out / "Phim A" / "DONE" / "Phim A_x0.8_sub.mp4")
        self.assertEqual(sv._ban_thu_xong("Phim A"),
                         self.out / "Phim A" / "thu3p" / "Phim A_thu3p_x0.8_sub.mp4")
        self.assertEqual(sv._tep_thu_ten("Phim A"), [self.out / "Phim A" / "thu3p"])
        # Bố cục cũ vẫn nhận.
        _tao(self.out / "Phim B" / "Phim B_x0.8_sub.mp4")
        _tao(self.out / "Phim B_thu3p" / "Phim B_thu3p_x0.8_sub.mp4")
        _tao(self.out / "Phim B_thu3p.mp4")
        self.assertEqual(sv._video_xong("Phim B/Phim B_x0.8"), self.out / "Phim B" / "Phim B_x0.8_sub.mp4")
        self.assertEqual(sv._ban_thu_xong("Phim B"), self.out / "Phim B_thu3p" / "Phim B_thu3p_x0.8_sub.mp4")
        self.assertEqual(set(sv._tep_thu_ten("Phim B")), {self.out / "Phim B_thu3p.mp4", self.out / "Phim B_thu3p"})

    def test_don_layout_doi_bo_cuc_cu(self):
        d = self.out / "Phim C"
        for duoi in (".mp4", "_vi.srt", "_sub.mp4", "_doc.mp4"):
            _tao(d / f"Phim C_x0.8{duoi}")
        _tao(d / "Phim C_d01_x0.8_sub.mp4")                       # đoạn của video dài: ở lại
        _tao(d / "Phim C_thu60_x0.8_sub.mp4")                      # bản nháp 60 giây: ở lại
        _tao(self.out / "Phim C_thu3p.mp4")
        _tao(self.out / "Phim C_thu3p" / "Phim C_thu3p_x0.8_sub.mp4")
        _tao(self.out / "Phim C_thu3p" / "Phim C_thu3p_x0.8_vi_audio.wav")
        _tao(self.out / "Le_x0.8_sub.mp4")                         # dạng phẳng cũ: để nguyên
        ghi = []
        n = st.don_layout(on_log=ghi.append)
        self.assertEqual(n, 5)
        self.assertTrue((d / "DONE" / "Phim C_x0.8_sub.mp4").is_file())
        self.assertTrue((d / "DONE" / "Phim C_x0.8_doc.mp4").is_file())
        self.assertFalse((d / "Phim C_x0.8_sub.mp4").exists())
        self.assertTrue((d / "Phim C_d01_x0.8_sub.mp4").is_file())
        self.assertTrue((d / "Phim C_thu60_x0.8_sub.mp4").is_file())
        self.assertTrue((d / "thu3p" / "Phim C_thu3p.mp4").is_file())
        self.assertTrue((d / "thu3p" / "Phim C_thu3p_x0.8_sub.mp4").is_file())
        self.assertFalse((self.out / "Phim C_thu3p").exists())
        self.assertFalse((self.out / "Phim C_thu3p.mp4").exists())
        self.assertTrue((self.out / "Le_x0.8_sub.mp4").is_file())
        self.assertEqual(st.don_layout(on_log=ghi.append), 0)     # chạy lại: không còn gì để dời
        rows = {r["base"]: r for r in st.scan_rows(thaytieng=True)}
        self.assertTrue(rows["Phim C/Phim C_x0.8"]["sub"])
        self.assertIn("Phim C/thu3p/Phim C_thu3p_x0.8", rows)

    def test_bang_link_tro_vao_done(self):
        self._dung_video()
        with patch.object(sv.q, "state", lambda: {"paused": False, "current": None, "pending": [],
                                                  "history": [], "tail": []}):
            ctx = sv._bang_ctx()
        r = next(x for x in ctx["rows"] if x["base"] == "Phim A/Phim A_x0.8")
        self.assertTrue(r["sub"])
        self.assertTrue(r["sub_path"].endswith(str(Path("DONE") / "Phim A_x0.8_sub.mp4")))
        self.assertTrue(r["co_thu"] and r["thu_xong"])            # bản thử trong thu3p/ vẫn nhận
        self.assertFalse(any(x["base"].startswith("Phim A/thu3p") for x in ctx["rows"]))  # thử không thành hàng


if __name__ == "__main__":
    unittest.main()
