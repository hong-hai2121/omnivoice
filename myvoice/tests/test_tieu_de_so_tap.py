# -*- coding: utf-8 -*-
"""Tiêu đề / mô tả đăng bài KHÔNG còn tên kênh (08/12/2026, user: "bỏ chữ Mimi audio đi,
số tập rồi tới nội dung"):
    YouTube 'Số 12 | Tên truyện' · TikTok 'Full Số 12 | Tên truyện' · bản dọc '[Full] Số 12 | …'
    · dòng tiêu đề trong mô tả 'Số 12 | Tên truyện'.
Tiêu đề / tên file KIỂU CŨ ('Mimi audio Số 12 | …', 'Full ở Mimi audio Số 12 - ….mp4') vẫn
phải bóc đúng tên truyện và vẫn tìm được video, vì kênh và kịch_bản/ đang đầy bản cũ.
15/12/2026 (user: "bỏ số tập đi, tiêu đề không còn số tập nữa"): cờ HIEN_SO_TAP = False → tiêu
đề chỉ còn tên truyện; số tập chỉ là mã nội bộ. Nhóm test có số chạy với cờ bật lại."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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


class TieuDeKhongSoTests(unittest.TestCase):
    """Mặc định từ 15/12/2026: không số tập ở bất cứ đâu ra ngoài kênh."""

    def test_co_mac_dinh_tat(self):
        self.assertFalse(tg.renderer.HIEN_SO_TAP)

    def test_tieu_de(self):
        for goc in ("Mẹ Chồng Nàng Dâu | Mimi audio", "Mimi audio Số 12 | Mẹ Chồng Nàng Dâu",
                    "Số 12 | Mẹ Chồng Nàng Dâu", "Mẹ Chồng Nàng Dâu (61 ký tự)"):
            self.assertEqual(tg.compose_youtube_title(goc, "12"), "Mẹ Chồng Nàng Dâu")
            self.assertEqual(tg.compose_tiktok_title(goc, "12"), "Full Mẹ Chồng Nàng Dâu")
            self.assertEqual(tg.compose_facebook_full_title(goc, "12"), "[Full] Mẹ Chồng Nàng Dâu")
        self.assertEqual(tg.compose_youtube_title("Số phận nàng dâu | Mimi audio", "5"), "Số phận nàng dâu")
        self.assertEqual(tg.compose_facebook_title("Mẹ Chồng | Mimi audio", "12", "#MimiAudio #TruyenAudio\nxx"),
                         "Mẹ Chồng #MimiAudio #TruyenAudio")

    def test_mo_ta_tag_hashtag(self):
        desc = "#MimiAudio #TruyenAudio\n\nBí Mật | Mimi audio\n\nQua tập truyện trên kênh Mimi audio, …"
        moi = "#MimiAudio #TruyenAudio\n\nBí Mật\n\nQua tập truyện trên kênh Mimi audio, …"
        self.assertEqual(tg.add_episode_to_description(desc, "204"), moi)
        self.assertEqual(tg.add_episode_to_description(moi, "204"), moi)                 # chạy lại không đổi
        self.assertEqual(tg.add_episode_to_description("Số 204 | Bí Mật\nxx", "204"), "Bí Mật\nxx")
        self.assertEqual(tg.add_episode_hashtag_top(desc, "204"), desc)
        self.assertEqual(tg.episode_hashtag("204"), "")
        tags = tg.cap_tags(["truyện audio", "mimi audio số 204", "full"], "204", "Bí Mật | Mimi audio")
        tags = tags[0] if isinstance(tags, tuple) else tags
        self.assertFalse([t for t in tags if "204" in t], tags)
        self.assertIn("truyện audio", tags)

    def test_thumbnail_khong_chua_cho_the_so(self):
        r = tg.renderer
        the = r.badge_zones()
        for mau in r.TEXT_CAM:
            self.assertFalse([z for z in the if z in r.text_cam_for(Path(mau))], mau)
        with patch.object(r, "HIEN_SO_TAP", True):
            self.assertTrue([z for z in the if z in r.text_cam_for(Path(next(iter(r.TEXT_CAM))))])

    def test_tim_video_ten_khong_so(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)
            (p / "Full Tên.mp4").write_bytes(b"x")
            (p / "[Full] Tên.mp4").write_bytes(b"x")
            self.assertEqual(fb.find_video_ngan(p).name, "Full Tên.mp4")
            self.assertEqual(fb.find_video_full(p).name, "[Full] Tên.mp4")
            self.assertEqual(dt.tim_video_tiktok(p, "ngan").name, "Full Tên.mp4")
            self.assertEqual(dt.tim_video_tiktok(p, "full").name, "[Full] Tên.mp4")


class LichFacebookKhongSoTests(unittest.TestCase):
    """Bài chờ lịch không ghi số tập: nhận ra nhờ giờ trong sổ, không đếm thành hai bài."""

    def test_gop_bai_trong_so(self):
        from datetime import datetime, timedelta
        gio = (datetime.now() + timedelta(days=1)).replace(microsecond=0, second=0)
        led = {"eps": {"260": {"video_id": "v1", "scheduled": gio.isoformat()}}}
        sched = [{"when": gio, "ep": None, "id": "p1", "edge": "scheduled_posts"}]
        with patch.object(fb, "fetch_scheduled", return_value=(sched, [], True)), \
             patch.object(fb, "verify_ledger", return_value=({"260": gio}, {}, [], True)):
            snap = fb.page_schedule(None, led)
        self.assertEqual([(s["when"], s["ep"]) for s in snap["slots"]], [(gio, 260)])


class TieuDeSoTapTests(unittest.TestCase):
    def setUp(self):
        p = patch.object(tg.renderer, "HIEN_SO_TAP", True)
        p.start()
        self.addCleanup(p.stop)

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
