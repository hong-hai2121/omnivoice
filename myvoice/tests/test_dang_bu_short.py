# -*- coding: utf-8 -*-
"""Dựng + đăng bù Short cho tập ĐÃ ĐĂNG (18/12/2026, user bật lại Short).

1. _batch_run_tts: facebook.mp4 đã đổi tên "[Full] …" sau khi đăng → doc_out là bản đó
   (giữ nguyên, TikTok lấy hình từ nó), không dựng lại bản dọc mới tên facebook.mp4.
3. Tắt TikTok 50% vẫn bật Short → Short cắt ≤2:50 đầu video dọc full (tts_output_steps).
2. queue_after_build: tập đã đăng vừa có short.mp4 mà chưa có Short trên kênh → xếp
   việc đăng Short, không xếp lượt đăng chính.

Không chạy TTS/ffmpeg, không đăng thật. Chạy từ gốc repo:
    venv\\Scripts\\python.exe -m unittest myvoice/tests/test_dang_bu_short.py
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from myvoice.web import steps
import amain_taogiong_gui as gui


def _chay_batch(folder: Path) -> dict:
    seen = {}

    def fake_run_tts(*a, **kw):
        seen.update(kw)
        return True

    app = gui.App.__new__(gui.App)
    app.progress = app.status = gui._NullWidget()
    ts = dict(mode="clone", voice_param="x.wav", chunk=160, make_video=True, effect=None,
              make_video_doc=True, doc_speed=1.25, ngang_speed=1.2, doc_from_ngang=False,
              doc_no_effect=True)
    (folder / "input.txt").write_text("Một câu. Hai câu.", encoding="utf-8")
    with patch.object(gui, "kiem_ban_dich_folder", return_value=[]), \
         patch.object(gui, "run_tts", side_effect=fake_run_tts), \
         patch("taogiong_chia_cau.write_preview"), \
         patch.object(gui.App, "_bring_to_front", create=True):
        try:
            app._batch_run_tts(folder, ts, "255")
        except Exception:
            pass            # phần sau run_tts (chốt độ dài audio…) không thuộc phép thử
    return seen


class TestDocOutDaDoiTen(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name)

    def test_dung_ban_full_khi_mat_facebook_mp4(self):
        full = self.folder / "[Full] Tên Truyện.mp4"
        full.write_bytes(b"0")
        seen = _chay_batch(self.folder)
        self.assertEqual(Path(seen["doc_out"]), full)

    def test_con_facebook_mp4_thi_giu_nhu_cu(self):
        (self.folder / "[Full] Tên Truyện.mp4").write_bytes(b"0")
        (self.folder / "facebook.mp4").write_bytes(b"0")
        seen = _chay_batch(self.folder)
        self.assertEqual(Path(seen["doc_out"]), self.folder / "facebook.mp4")

    def test_tap_moi_chua_co_gi(self):
        seen = _chay_batch(self.folder)
        self.assertEqual(Path(seen["doc_out"]), self.folder / "facebook.mp4")


class TestXepDangShortBu(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name)

    def _xep(self, *, da_dang, co_short, da_co_short=False):
        if da_dang:
            (self.folder / "youtube_upload.json").write_text("{}", encoding="utf-8")
        with patch.object(steps.core, "episode_folder", return_value=self.folder), \
             patch.object(steps.core, "seo_docx_valid", return_value=True), \
             patch.object(steps.core, "video_hop_le", return_value=co_short), \
             patch.object(steps.core, "_short_posted", return_value=da_co_short), \
             patch.object(steps.core, "facebook_auto", return_value=False), \
             patch.object(steps, "queue_short") as qs, \
             patch.object(steps, "queue_upload") as qu:
            steps.queue_after_build("255", True)
        return qs, qu

    def test_da_dang_co_short_moi_thi_dang_short(self):
        qs, qu = self._xep(da_dang=True, co_short=True)
        qs.assert_called_once_with("255")
        qu.assert_not_called()

    def test_da_dang_da_co_short_thi_khong_xep(self):
        qs, qu = self._xep(da_dang=True, co_short=True, da_co_short=True)
        qs.assert_not_called()
        qu.assert_not_called()

    def test_da_dang_khong_co_short_mp4(self):
        qs, qu = self._xep(da_dang=True, co_short=False)
        qs.assert_not_called()
        qu.assert_not_called()

    def test_chua_dang_thi_dang_chinh(self):
        qs, qu = self._xep(da_dang=False, co_short=True)
        qu.assert_called_once_with("255")
        qs.assert_not_called()


class TestShortKhongCanTikTok(unittest.TestCase):
    """18/12/2026: tắt TikTok 50% mà vẫn bật Short → Short cắt từ video dọc full."""

    def test_tat_tiktok_van_can_short(self):
        o = dict(make_video=True, make_video_doc=True, make_tiktok=False, make_short=True)
        self.assertIn("video_short", steps.core.tts_output_steps(o))
        self.assertNotIn("video_tiktok", steps.core.tts_output_steps(o))

    def test_tat_ca_doc_lan_tiktok_thi_khong_co_short(self):
        o = dict(make_video=True, make_video_doc=False, make_tiktok=False, make_short=True)
        self.assertNotIn("video_short", steps.core.tts_output_steps(o))

    def test_tat_short(self):
        o = dict(make_video=True, make_video_doc=True, make_tiktok=True, make_short=False)
        self.assertNotIn("video_short", steps.core.tts_output_steps(o))


class TestTieuDeShort(unittest.TestCase):
    """18/12/2026: tiêu đề Short y hệt video dài (không còn 'Full … #Shorts')."""

    def test_trung_video_dai(self):
        import dang_tap_youtube as up
        b = {"title": "Người Yêu Qua Mạng Gửi Ảnh Anh Trai Tôi",
             "title_tiktok": "Full Người Yêu Qua Mạng Gửi Ảnh Anh Trai Tôi"}
        self.assertEqual(up.short_title(b, 100), b["title"])

    def test_thieu_tieu_de_chinh_thi_lui_ve_tiktok(self):
        import dang_tap_youtube as up
        self.assertEqual(up.short_title({"title": "", "title_tiktok": "Full X"}, 100), "Full X")


if __name__ == "__main__":
    unittest.main()
