# -*- coding: utf-8 -*-
"""Tiêu đề / mô tả đăng bài KHÔNG còn tên kênh (08/12/2026, user: "bỏ chữ Mimi audio đi,
số tập rồi tới nội dung"):
    YouTube 'Số 12 | Tên truyện' · TikTok 'Full Số 12 | Tên truyện' · bản dọc '[Full] Số 12 | …'
    · dòng tiêu đề trong mô tả 'Số 12 | Tên truyện'.
Tiêu đề / tên file KIỂU CŨ ('Mimi audio Số 12 | …', 'Full ở Mimi audio Số 12 - ….mp4') vẫn
phải bóc đúng tên truyện và vẫn tìm được video, vì kênh và kịch_bản/ đang đầy bản cũ."""
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from myvoice.web import core   # noqa: F401,E402  (đưa YOUTUBE / TRINHDUYET vào sys.path)
import thumbnail_gui as tg         # noqa: E402
import dang_tap_trinhduyet as dt   # noqa: E402
import dang_video_youtube as dy    # noqa: E402

FB_DIR = REPO / "myvoice" / "FACEBOOK"
if str(FB_DIR) not in sys.path:
    sys.path.insert(0, str(FB_DIR))
import dang_video_facebook as fb   # noqa: E402


class TieuDeSoTapTests(unittest.TestCase):
    def test_tieu_de_youtube_tiktok_facebook(self):
        self.assertEqual(tg.compose_youtube_title("Mẹ Chồng Nàng Dâu | Mimi audio", "12"), "Số 12 | Mẹ Chồng Nàng Dâu")
        self.assertEqual(tg.compose_youtube_title("Mimi audio Số 12 | Mẹ Chồng Nàng Dâu", "12"), "Số 12 | Mẹ Chồng Nàng Dâu")
        self.assertEqual(tg.compose_youtube_title("Số 12 | Mẹ Chồng Nàng Dâu", "12"), "Số 12 | Mẹ Chồng Nàng Dâu")  # chạy lại
        self.assertEqual(tg.compose_youtube_title("Số 12 | Mẹ Chồng Nàng Dâu", "13"), "Số 13 | Mẹ Chồng Nàng Dâu")  # đổi số
        self.assertEqual(tg.compose_youtube_title("Mẹ Chồng (61 ký tự)", ""), "Mẹ Chồng")
        self.assertEqual(tg.compose_youtube_title("Số phận nàng dâu | Mimi audio", "5"), "Số 5 | Số phận nàng dâu")
        self.assertEqual(tg.compose_tiktok_title("Mẹ Chồng | Mimi audio", "12"), "Full Số 12 | Mẹ Chồng")
        self.assertEqual(tg.compose_tiktok_title("Full ở Mimi audio Số 12 | Mẹ Chồng", "12"), "Full Số 12 | Mẹ Chồng")
        self.assertEqual(tg.compose_facebook_full_title("Mẹ Chồng | Mimi audio", "111"), "[Full] Số 111 | Mẹ Chồng")
        self.assertEqual(tg.compose_facebook_title("Mẹ Chồng | Mimi audio", "12", "#MimiAudioSo12 #TruyenAudio\nxx"),
                         "Số 12 | Mẹ Chồng #MimiAudioSo12 #TruyenAudio")
        self.assertEqual(tg.strip_title_decorations("Fullmetal Alchemist | Mimi audio Số 3"), "Fullmetal Alchemist")
        self.assertEqual(tg.strip_title_decorations("[Full] Số 3 | Tên"), "Tên")

    def test_mo_ta_chi_doi_dong_tieu_de(self):
        desc = ("#MimiAudioSo204 #MimiAudio #TruyenAudio\n\nBí Mật Sau Cuộc Đời | Mimi audio\n\n"
                "Qua tập truyện trên kênh Mimi audio, …\n👉 Đăng ký Mimi audio.\n#truyenfull")
        d2 = tg.add_episode_to_description(desc, "204")
        self.assertEqual(d2, "#MimiAudioSo204 #MimiAudio #TruyenAudio\n\nSố 204 | Bí Mật Sau Cuộc Đời\n\n"
                             "Qua tập truyện trên kênh Mimi audio, …\n👉 Đăng ký Mimi audio.\n#truyenfull")
        self.assertEqual(tg.add_episode_to_description(d2, "204"), d2)              # chạy lại không đổi
        self.assertEqual(tg.add_episode_to_description("Mô tả | Mimi audio Số 204", "204"), "Số 204 | Mô tả")
        self.assertEqual(tg.add_episode_to_description(desc, ""), desc)
        self.assertEqual(tg.add_episode_to_description("không có dòng tiêu đề", "9"), "không có dòng tiêu đề")

    def test_khoa_so_trung_cu_moi_cung_khoa(self):
        for f in (dt.title_key, dy.title_key):
            self.assertEqual(f("Số 12 | Mẹ Chồng"), "mẹ chồng")
            self.assertEqual(f("Full Số 12 | Mẹ Chồng #Shorts"), "mẹ chồng")
            self.assertEqual(f("Full ở Mimi audio Số 12 | Mẹ Chồng #Shorts (61 ký tự)"), "mẹ chồng")
            self.assertEqual(f("Mimi audio Số 156 | Mẹ Chồng"), f("[Full] Số 156 | Mẹ Chồng"))

    def test_facebook_doc_so_tap_va_tim_video(self):
        self.assertEqual(fb._ep_of("Số 42 | Tên truyện"), 42)
        self.assertEqual(fb._ep_of("Full Số 42 | Tên truyện #MimiAudioSo42"), 42)
        self.assertEqual(fb._ep_of("[Full] Số 7 | Tên"), 7)
        self.assertIsNone(fb._ep_of("Nội dung có số 3 lần nhắc"))
        self.assertEqual(fb._ep_of("Full ở Mimi audio Số 42 - Tên"), 42)          # bài cũ trên Page
        self.assertEqual(fb.title_for({"title": "Số 12 | Mẹ Chồng", "title_tiktok": "Full Số 12 | Mẹ Chồng",
                                       "title_facebook": "Số 12 | Mẹ Chồng #MimiAudioSo12"}, "12", "ngan"),
                         "Full Số 12 | Mẹ Chồng #MimiAudioSo12")
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)
            (p / "Full ở Mimi audio Số 156 - Tên.mp4").write_bytes(b"x")
            self.assertEqual(fb.find_video_ngan(p).name, "Full ở Mimi audio Số 156 - Tên.mp4")   # tên file cũ
            (p / "Full ở Mimi audio Số 156 - Tên.mp4").unlink()
            (p / "Full Số 156 - Tên.mp4").write_bytes(b"x")
            self.assertEqual(fb.find_video_ngan(p).name, "Full Số 156 - Tên.mp4")
            (p / "[Full] Số 156 - Tên.mp4").write_bytes(b"x")
            self.assertEqual(fb.find_video_full(p).name, "[Full] Số 156 - Tên.mp4")


if __name__ == "__main__":
    unittest.main()
