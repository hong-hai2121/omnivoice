# -*- coding: utf-8 -*-
"""Nhạc nền cho video DỌC trọn tập (ô 🎼 ở khối Video dọc, 27/11/2026).

Chạy:  python -m unittest tests.test_nhac_doc
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

GOC = Path(__file__).resolve().parent.parent
for p in (GOC / "scripts", GOC / "web", GOC):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import amain_taogiong_gui as gui   # noqa: E402
import don_rac                     # noqa: E402
import video_short as vs           # noqa: E402


class TheNhac(unittest.TestCase):
    """Thẻ nhạc cạnh facebook.mp4 — Short không được lấy bản dọc CÓ nhạc làm nguồn sạch."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.fb = self.d / "facebook.mp4"
        self.fb.write_bytes(b"x" * 10)
        self.tk = self.d / "tiktok.mp4"

    def test_ban_doc_khong_nhac_van_la_nguon_sach(self):
        self.assertFalse(vs.co_nhac(self.fb))
        self.assertEqual(vs.find_no_music_video(self.tk), self.fb)

    def test_ban_doc_co_nhac_thi_short_khong_lay(self):
        vs.danh_dau_nhac(self.fb, True)
        self.assertTrue(vs.co_nhac(self.fb))
        self.assertIsNone(vs.find_no_music_video(self.tk))

    def test_dung_lai_khong_nhac_thi_go_the(self):
        vs.danh_dau_nhac(self.fb, True)
        vs.danh_dau_nhac(self.fb, False)
        self.assertFalse(vs.co_nhac(self.fb))
        self.assertEqual(vs.find_no_music_video(self.tk), self.fb)


class ChenNhacNen(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.giong = self.d / "output.wav"
        self.giong.write_bytes(b"g" * 5000)
        self.mix = self.d / "facebook_bgm.wav"
        self.nhac = self.d / "a.mp3"

    def _chay(self, reuse=False, tron=None):
        tron = tron or MagicMock(side_effect=lambda g, m, db, out, loop=False: out)
        with patch.object(gui, "_mix_bg_music", tron), \
                patch.object(gui.logging, "info"), patch.object(gui.logging, "warning"):
            return gui._chen_nhac_nen(self.giong, self.nhac, self.mix, -15, reuse, "video dọc"), tron

    def test_tron_dung_bai_va_luon_lap_toi_het(self):
        (audio, co), tron = self._chay()
        self.assertEqual((audio, co), (self.mix, True))
        self.assertEqual(tron.call_args.args[1], self.nhac)
        self.assertEqual(tron.call_args.args[2], -15.0)
        self.assertTrue(tron.call_args.kwargs["loop"])

    def test_ffmpeg_loi_thi_giu_giong(self):
        (audio, co), _ = self._chay(tron=MagicMock(side_effect=RuntimeError("ffmpeg")))
        self.assertEqual((audio, co), (self.giong, False))

    def test_dung_lai_ban_tron_cu(self):
        self.mix.write_bytes(b"m" * 5000)
        (audio, co), tron = self._chay(reuse=True)
        self.assertEqual((audio, co), (self.mix, True))
        tron.assert_not_called()


class ChonNhacTap(unittest.TestCase):
    """Mỗi tập MỘT bài: bốc ngẫu nhiên, nhớ trong thư mục tập, dựng lại thì giữ bài cũ."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def _chon(self, giu_cu, nhac=("a.mp3", "b.mp3", "c.mp3"), boc=None):
        with patch.object(gui, "list_music_files", return_value=list(nhac)), \
                patch("random.choice", boc or (lambda ds: ds[0])), \
                patch.object(gui.logging, "info"), patch.object(gui.logging, "warning"):
            return gui._chon_nhac_tap(self.d, giu_cu)

    def test_boc_mot_bai_va_nho_lai(self):
        bai = self._chon(False, boc=lambda ds: "b.mp3")
        self.assertEqual(bai, gui.MUSIC_DIR / "b.mp3")
        self.assertEqual((self.d / gui.NHAC_TAP_FILE).read_text(encoding="utf-8"), "b.mp3")

    def test_dung_lai_thi_giu_bai_da_chon(self):
        self._chon(False, boc=lambda ds: "b.mp3")
        self.assertEqual(self._chon(True, boc=lambda ds: "c.mp3"), gui.MUSIC_DIR / "b.mp3")

    def test_tao_giong_moi_thi_boc_bai_moi(self):
        self._chon(False, boc=lambda ds: "b.mp3")
        self.assertEqual(self._chon(False, boc=lambda ds: "c.mp3"), gui.MUSIC_DIR / "c.mp3")

    def test_bai_cu_da_bi_xoa_khoi_music_thi_boc_lai(self):
        self._chon(False, boc=lambda ds: "b.mp3")
        self.assertEqual(self._chon(True, nhac=("a.mp3",)), gui.MUSIC_DIR / "a.mp3")

    def test_music_trong_thi_khong_co_nhac(self):
        self.assertIsNone(self._chon(False, nhac=()))


class CaiDat(unittest.TestCase):
    def test_chi_con_mot_o_nhac(self):
        d = gui.OPTS_DEFAULTS
        self.assertIn("tiktok_music", d)
        for k in ("doc_music", "doc_music_loop", "doc_music_db", "tiktok_music_loop"):
            self.assertNotIn(k, d)

    def test_run_tts_khong_con_tuy_chon_lap_rieng(self):
        import inspect
        ts = inspect.signature(gui.run_tts).parameters
        self.assertIn("tiktok_music", ts)
        for k in ("doc_music", "doc_music_loop", "tiktok_music_loop"):
            self.assertNotIn(k, ts)

    def test_don_rac_don_ban_tron_cua_video_doc(self):
        self.assertIn("facebook_bgm.wav", don_rac.FILE_RAC)


if __name__ == "__main__":
    unittest.main()
