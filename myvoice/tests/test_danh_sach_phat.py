# -*- coding: utf-8 -*-
"""📚 Danh sách phát theo thể loại (10/12/2026): YOUTUBE/danh_sach_phat.py — so khớp tên AI
trả về với danh sách trên kênh, tạo mới khi thiếu, thêm video; upload_episode ghi kết quả vào
youtube_upload.json. Không gọi API thật: client YouTube được giả lập."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
for _p in ("myvoice/YOUTUBE", "myvoice/scripts"):
    sys.path.insert(0, str(REPO / _p))
import danh_sach_phat as d  # noqa: E402

KENH = [
    "Truyện Kỳ Ảo – Linh Dị, Mạt Thế | Mimi Audio",
    "Ngôn Tình Hiện Đại – Vườn Trường | Mimi Audio",
    "Truyện Tâm Lý Xã Hội – Gia Đình, Hôn Nhân | Mimi Audio",
    "Xuyên Không, Xuyên Sách, Trùng Sinh, Hệ Thống | Mimi Audio",
    "Thiên Kim Thật Giả – Hào Môn | Mimi Audio",
    "Truyện Tiên Hiệp – Tu Tiên, Huyền Huyễn | Mimi Audio",
    "Truyện Cổ Đại – Cung Đấu, Trạch Đấu | Mimi Audio",
]
DS = [{"id": f"PL{i}", "title": t, "count": i, "privacy": "public"} for i, t in enumerate(KENH)]


class _Req:
    def __init__(self, out):
        self.out = out

    def execute(self):
        return self.out


class FakeYouTube:
    """playlists().list/insert + playlistItems().insert ghi lại lời gọi."""
    def __init__(self, items=DS, fail_items=False):
        self.items, self.calls, self.fail_items = list(items), [], fail_items

    def playlists(self):
        yt = self

        class P:
            def list(self, **kw):
                return _Req({"items": [{"id": x["id"], "snippet": {"title": x["title"]},
                                        "contentDetails": {"itemCount": x["count"]},
                                        "status": {"privacyStatus": x["privacy"]}} for x in yt.items]})

            def insert(self, **kw):
                yt.calls.append(("playlists.insert", kw["body"]))
                return _Req({"id": "PLnew", "snippet": {"title": kw["body"]["snippet"]["title"]}})
        return P()

    def playlistItems(self):
        yt = self

        class I:
            def insert(self, **kw):
                if yt.fail_items:
                    raise RuntimeError("quotaExceeded")
                yt.calls.append(("items.insert", kw["body"]))
                return _Req({})
        return I()


class KhopTenTests(unittest.TestCase):
    def test_bo_va_them_hau_to(self):
        self.assertEqual(d.bo_hau_to("Thiên Kim Thật Giả – Hào Môn | Mimi Audio"), "Thiên Kim Thật Giả – Hào Môn")
        self.assertEqual(d.bo_hau_to("  Hào Môn |mimi audio "), "Hào Môn")
        self.assertEqual(d.them_hau_to("Hào Môn"), "Hào Môn | Mimi Audio")
        self.assertEqual(d.them_hau_to("Hào Môn | Mimi Audio"), "Hào Môn | Mimi Audio")
        self.assertEqual(d.them_hau_to(""), "")

    def test_khop_dung_gan_dung_va_khong_khop(self):
        ten = lambda m: m["title"] if m else None  # noqa: E731
        self.assertEqual(ten(d.tim_khop("Truyện Cổ Đại – Cung Đấu, Trạch Đấu", DS)), KENH[6])
        self.assertEqual(ten(d.tim_khop("truyen co dai - cung dau, trach dau | mimi audio", DS)), KENH[6])
        self.assertEqual(ten(d.tim_khop("Thiên Kim Thật Giả", DS)), KENH[4])       # AI chép thiếu
        self.assertEqual(ten(d.tim_khop("Hào Môn", DS)), KENH[4])                   # 2 từ nằm trọn
        self.assertEqual(ten(d.tim_khop("Tiên Hiệp – Tu Tiên", DS)), KENH[5])
        self.assertEqual(ten(d.tim_khop("Xuyên Không, Xuyên Sách, Trùng Sinh, Hệ Thống", DS)), KENH[3])
        self.assertEqual(ten(d.tim_khop("Ngôn Tình Hiện Đại", DS)), KENH[1])
        self.assertIsNone(d.tim_khop("Truyện Trinh Thám – Phá Án", DS))            # thể loại mới
        self.assertIsNone(d.tim_khop("Truyện", DS))                                 # 1 từ: không đoán
        self.assertIsNone(d.tim_khop("", DS))
        self.assertIsNone(d.tim_khop("Hào Môn", []))

    def test_ten_the_loai_cho_de_bai(self):
        """15/12/2026: đúng các nhóm cố định (16/12: thêm Tâm Lý Xã Hội, bỏ Vườn Trường), không phụ thuộc kênh đang có danh sách nào."""
        self.assertEqual(d.ten_the_loai(), [d.bo_hau_to(KENH[i]) for i in (6, 3, 4, 2)])
        with patch.object(d, "lay_danh_sach", side_effect=AssertionError("không được đọc kênh")):
            self.assertEqual(d.ten_the_loai_cho_de_bai(), "; ".join(f'"{t}"' for t in d.ten_the_loai()))

    def test_tim_nhom(self):
        self.assertEqual(d.tim_nhom("Hào Môn"), d.bo_hau_to(KENH[4]))
        self.assertEqual(d.tim_nhom(KENH[6]), d.bo_hau_to(KENH[6]))
        self.assertEqual(d.tim_nhom(KENH[2]), d.bo_hau_to(KENH[2]))
        for ngoai in (KENH[0], KENH[5], KENH[1], "Ngôn Tình Hiện Đại", "Truyện Trinh Thám – Phá Án", "", None):
            self.assertEqual(d.tim_nhom(ngoai), "", ngoai)


class XepVaoDanhSachTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = patch.object(d, "CACHE_FILE", Path(self.tmp.name) / "danh_sach_phat.json")
        p.start()
        self.addCleanup(p.stop)
        self.logs = []

    def test_co_san_thi_them_khong_tao(self):
        yt = FakeYouTube()
        r = d.xep_vao_danh_sach("vid1", "Thiên Kim Thật Giả – Hào Môn", self.logs.append, youtube=yt)
        self.assertEqual(r, {"playlist_id": "PL4", "playlist_title": KENH[4], "created": False})
        self.assertEqual([c[0] for c in yt.calls], ["items.insert"])
        self.assertEqual(yt.calls[0][1]["snippet"], {"playlistId": "PL4",
                                                      "resourceId": {"kind": "youtube#video", "videoId": "vid1"}})
        self.assertTrue(d.CACHE_FILE.is_file())                      # doc_api ghi cache
        self.assertEqual(len(d.doc_cache()), 7)

    def test_ngoai_nhom_thi_khong_xep_khong_tao(self):
        """Kể cả danh sách cũ CÒN trên kênh (Kỳ Ảo, Tiên Hiệp, Vườn Trường) cũng không xếp."""
        for ten in ("Truyện Trinh Thám – Phá Án, Kỳ Án", KENH[0], KENH[5], KENH[1]):
            yt = FakeYouTube()
            self.assertIsNone(d.xep_vao_danh_sach("vid", ten, self.logs.append, youtube=yt))
            self.assertEqual(yt.calls, [], ten)
        self.assertTrue(any("không thuộc 4 nhóm" in m for m in self.logs))

    def test_nhom_bi_xoa_tren_kenh_thi_tao_lai_cong_khai_co_hau_to(self):
        con = [x for x in DS if x["title"] != KENH[4]]
        yt = FakeYouTube(items=con)
        r = d.xep_vao_danh_sach("vid2", "Hào Môn", self.logs.append, youtube=yt)
        self.assertEqual(r["created"], True)
        self.assertEqual(r["playlist_title"], KENH[4])
        self.assertEqual([c[0] for c in yt.calls], ["playlists.insert", "items.insert"])
        body = yt.calls[0][1]
        self.assertEqual(body["status"], {"privacyStatus": "public"})
        self.assertEqual(body["snippet"]["title"], KENH[4])
        self.assertEqual(yt.calls[1][1]["snippet"]["playlistId"], "PLnew")
        self.assertTrue(any("ĐÃ TẠO" in m for m in self.logs))
        self.assertIn("PLnew", [x["id"] for x in d.doc_cache()])    # cache có mục mới
        # Không cho tạo mới → bỏ qua, không gọi gì thêm
        yt2 = FakeYouTube(items=con)
        self.assertIsNone(d.xep_vao_danh_sach("vid3", "Hào Môn", self.logs.append, youtube=yt2,
                                              tao_moi_neu_thieu=False))
        self.assertEqual(yt2.calls, [])

    def test_ten_rong_hoac_loi_api_khong_nem(self):
        self.assertIsNone(d.xep_vao_danh_sach("vid", "", self.logs.append, youtube=FakeYouTube()))
        self.assertIsNone(d.xep_vao_danh_sach("", "Hào Môn", self.logs.append, youtube=FakeYouTube()))
        r = d.xep_vao_danh_sach("vid", "Hào Môn", self.logs.append, youtube=FakeYouTube(fail_items=True))
        self.assertIsNone(r)
        self.assertTrue(any("Không xếp được" in m and "quotaExceeded" in m for m in self.logs))

    def test_lay_danh_sach_loi_api_thi_dung_cache(self):
        d.ghi_cache(DS[:3])
        with patch.object(d, "doc_api", side_effect=RuntimeError("offline")):
            got = d.lay_danh_sach(self.logs.append)
        self.assertEqual([x["title"] for x in got], KENH[:3])
        self.assertTrue(any("cache" in m for m in self.logs))


class UploadEpisodeGhiPlaylistTests(unittest.TestCase):
    """upload_episode gọi xep_vao_danh_sach với tên AI chọn và ghi vào bản ghi."""
    def test_ghi_vao_youtube_upload_json(self):
        import dang_tap_youtube as up
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            (folder / up.VIDEO_NAME).write_bytes(b"v")
            goi = []
            fake_pl = {"playlist_id": "PL4", "playlist_title": KENH[4], "created": False}
            with patch("dang_video_youtube.upload_video", return_value="VID123"), \
                 patch("dang_video_youtube.duplicate_title_on_channel", return_value=None), \
                 patch("dang_video_youtube.next_publish_slot", return_value=None), \
                 patch.object(up, "load_settings", return_value={"privacy": "unlisted"}), \
                 patch.object(up, "upload_short", return_value=None), \
                 patch.object(up, "_current_channel_id", return_value="UC"), \
                 patch.object(up, "rename_doc", return_value=None), \
                 patch("danh_sach_phat.xep_vao_danh_sach",
                       side_effect=lambda vid, ten, log: goi.append((vid, ten)) or fake_pl):
                rec = up.upload_episode(folder, "226", {"title": "Mimi audio Số 226 | Truyện thử",
                                                        "desc": "mô tả", "tags": "a, b",
                                                        "playlist": "Thiên Kim Thật Giả – Hào Môn"},
                                        lambda m, lv="info": None)
            self.assertEqual(goi, [("VID123", "Thiên Kim Thật Giả – Hào Môn")])
            self.assertEqual(rec["playlist"], KENH[4])
            self.assertEqual(rec["playlist_id"], "PL4")
            self.assertEqual(rec["playlist_ai"], "Thiên Kim Thật Giả – Hào Môn")
            self.assertFalse(rec["playlist_created"])
            saved = json.loads((folder / up.RECORD_NAME).read_text(encoding="utf-8"))
            self.assertEqual(saved["playlist_id"], "PL4")


if __name__ == "__main__":
    unittest.main()
