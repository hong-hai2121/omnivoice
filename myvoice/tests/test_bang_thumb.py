# -*- coding: utf-8 -*-
"""Cột 🖼 Thumb của bảng Kết quả myvideo có nút (05/12/2026 — user: "chỗ thumbnail đã có nút
tạo đâu" → "không vẽ nữa, ấn chọn cảnh thì tải cảnh đó xuống Downloads"): 🖼 Chọn cảnh → popup
_thumb.html phát video ① phóng theo khối ④, ⬇ GET /thumb/khung trả JPG attachment; ⏳ khi
thumbnail_video đang vẽ / đã xếp (nút khối ⑤); có ảnh → ✔ + 👁 Xem (/mo-thumb mở ảnh)."""
import json
import re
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
from starlette.testclient import TestClient  # noqa: E402

A = "Phim A/Phim A_x0.8"          # đủ ①②③④, có thumb
B = "Phim B/Phim B_x0.8"          # mới có ①, chưa thumb


def _tao(p: Path, noi_dung: bytes = b"x") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(noi_dung)
    return p


def _viec(title, steps, step_index=0):
    return {"id": 1, "title": title, "status": "running", "step_index": step_index,
            "step_total": len(steps), "step_label": steps[step_index], "steps": steps,
            "created": "", "started": "", "finished": "", "message": "", "chi_tiet": ""}


class BangThumbTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="th_"))
        cls.out = cls.tmp / "output"
        cls.caidat = cls.tmp / "web_settings.json"
        cls.xep, cls.mo = [], []
        cls.tt = {"paused": False, "current": None, "pending": [], "history": [], "busy": False, "tail": []}
        cls._va = [patch.object(sv, "SETTINGS_FILE", cls.caidat),
                   patch.object(sv, "OUTPUT_DIR", cls.out), patch.object(st, "OUTPUT_DIR", cls.out),
                   patch.object(ct, "KHO_FILE", cls.tmp / "chinh_truoc.json"),
                   patch.object(ct, "XEM_DIR", cls.tmp / "xemtruoc"),
                   patch.object(sv.q, "enqueue", lambda title, steps: cls.xep.append((title, steps))),
                   patch.object(sv.q, "state", lambda: cls.tt),
                   patch.object(sv.q, "note", lambda *a, **k: None),
                   patch.object(sv.os, "startfile", lambda p: cls.mo.append(Path(p)), create=True)]
        for p in cls._va:
            p.start()
        cls.c = TestClient(sv.app)
        cls.c.cookies.set(sv.COOKIE, sv.TOKEN)

    @classmethod
    def tearDownClass(cls):
        for p in cls._va:
            p.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.xep.clear()
        self.mo.clear()
        self.tt.update(current=None, pending=[])
        shutil.rmtree(self.out, ignore_errors=True)
        self.out.mkdir()
        self.caidat.write_text(json.dumps({"kieusub": "hopbo"}), encoding="utf-8")
        for duoi in (".mp4", ".srt", "_vi.srt", "_vi_audio.wav", "_vi_sapxep.srt", "_thumb.jpg"):
            _tao(self.out / f"{A}{duoi}")
        _tao(self.out / "Phim A" / "DONE" / "Phim A_x0.8_sub.mp4")
        for duoi in (".mp4", ".srt"):
            _tao(self.out / f"{B}{duoi}")

    def _hang(self, ten: str) -> str:
        bang = self.c.get("/partials/bang")
        self.assertEqual(bang.status_code, 200)
        hang = [h for h in re.findall(r"(?s)<tr class=\"[^\"]*\">.*?</tr>", bang.text) if f"/{ten}</a>" in h]
        self.assertEqual(len(hang), 1, bang.text)
        return hang[0]

    def _nhan(self, r) -> str:
        self.assertEqual(r.status_code, 200)
        return re.search(r'(?s)hx-swap-oob="innerHTML:#tinnhan">(.*?)</div>', r.text).group(1)

    def test_nut_theo_trang_thai(self):
        a, b = self._hang("Phim A_x0.8"), self._hang("Phim B_x0.8")
        # Có ảnh → ✔ + 👁 Xem + 🖼 Vẽ lại (force, hỏi lại); không có nút Tạo.
        self.assertRegex(a, r'(?s)hx-post="/mo-thumb"[^>]*>👁 Xem</button>')
        # 05/12/2026: 🖼 Chọn cảnh (có ảnh hay chưa) đều MỞ POPUP, không xếp việc vẽ.
        self.assertRegex(a, r'(?s)hx-get="/partials/thumb\?base=Phim%20A/Phim%20A_x0.8"[^>]*hx-target="#socau"[^>]*>🖼 Chọn cảnh</button>')
        self.assertNotIn('hx-post="/thumb"', a + b)
        self.assertRegex(b, r'(?s)hx-get="/partials/thumb\?base=Phim%20B/Phim%20B_x0.8"[^>]*>🖼 Chọn cảnh</button>')
        self.assertNotIn(">👁 Xem</button>", b)
        self.assertNotIn("Tạo thumb", a + b)
        self.assertNotIn("Vẽ lại", a + b)
        bang = self.c.get("/partials/bang").text
        self.assertIn("<b>🖼 Chọn cảnh</b>", bang)             # dòng chú thích dưới bảng

    def test_popup_chon_khung_hinh(self):
        self.caidat.write_text(json.dumps({"kieusub": "hopbo", "zoom": "20", "zoom_y": "-40"}), encoding="utf-8")
        (self.out / "Phim A" / "Phim A_x0.8_seo.json").write_text(json.dumps({"title": "Tiêu đề A"}), encoding="utf-8")
        r = self.c.get("/partials/thumb", params={"base": A})
        self.assertEqual(r.status_code, 200)
        h = r.text
        self.assertIn('class="modal"', h)
        self.assertIn('src="/chinhtruoc/tep?f=Phim%20A/Phim%20A_x0.8.mp4"', h)      # video ①, không phải _sub
        self.assertIn("scale(1.200)", h)                                              # phóng 20% như khối ④
        self.assertIn("translateY(4.000%)", h)                                        # −(−40)·(1.2−1)/2 = +4
        self.assertIn("phóng to 20%, dọc -40", h)
        self.assertIn("Tiêu đề A", h)
        self.assertIn('data-copy="Tiêu đề A"', h)                                     # copy để ghép ngoài
        self.assertIn("Phim%20A_x0.8_thumb.jpg", h)                                   # ảnh đang có
        # ⬇ tải cảnh: nút mang base + tên file, KHÔNG xếp việc vẽ, không tự đóng popup.
        self.assertRegex(h, r'<button[^>]*id="thLay"[^>]*data-base="Phim A/Phim A_x0.8"[^>]*data-ten="Phim A"[^>]*>⬇ Tải cảnh này về Downloads</button>')
        self.assertIn('fetch(`/thumb/khung?base=', h)
        self.assertNotIn('hx-post="/thumb"', h)
        self.assertNotIn("dong-sau", h)
        self.assertNotIn("📸", h)
        # Ảnh thumbnail xem được qua /chinhtruoc/tep (trước chỉ cho .mp4/.wav).
        self.assertEqual(self.c.get("/chinhtruoc/tep", params={"f": "Phim A/Phim A_x0.8_thumb.jpg"}).status_code, 200)
        # Không phóng → giữ nguyên; chưa có ảnh/SEO → nói rõ.
        self.caidat.write_text(json.dumps({"kieusub": "hopbo"}), encoding="utf-8")
        h = self.c.get("/partials/thumb", params={"base": B}).text
        self.assertIn("scale(1.000)", h)
        self.assertIn("giữ nguyên hình", h)
        self.assertIn("Chưa có bộ SEO", h)
        self.assertIn("Chưa tải cảnh nào.", h)
        # Chưa có video ① / tên sai → lời báo, không có nút 📸.
        h = self.c.get("/partials/thumb", params={"base": "Phim C/Phim C_x0.8"}).text
        self.assertIn("chưa có video ①", h)
        self.assertNotIn("⬇ Tải cảnh", h)
        self.assertIn("Tên không hợp lệ", self.c.get("/partials/thumb", params={"base": "../x"}).text)

    def test_tai_khung_tra_jpg_dung_giay_va_zoom(self):
        self.caidat.write_text(json.dumps({"kieusub": "hopbo", "zoom": "20", "zoom_y": "-40"}), encoding="utf-8")
        goi = []

        def gia(video, giay, zoom, zoom_y, ra):
            goi.append((video, giay, zoom, zoom_y))
            ra.write_bytes(b"\xff\xd8JPEGGIA\xff\xd9")
            return ""

        with patch.object(sv, "_lay_khung", gia):
            r = self.c.get("/thumb/khung", params={"base": A, "giay": "123.456"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["content-type"], "image/jpeg")
        self.assertIn("attachment", r.headers["content-disposition"])
        self.assertIn("Phim%20A_123.5s.jpg", r.headers["content-disposition"])   # tên bỏ _x0.8 + mốc giây
        self.assertEqual(r.content, b"\xff\xd8JPEGGIA\xff\xd9")
        self.assertEqual(goi, [(self.out / "Phim A" / "Phim A_x0.8.mp4", 123.456, 20, -40)])   # video ①, zoom khối ④
        self.assertEqual(self.xep, [])                                             # không xếp việc vẽ
        # Không có file tạm bỏ sót.
        self.assertEqual(list(Path(sv.tempfile.gettempdir()).glob("omnivideo_khung_*.jpg")), [])
        # Lỗi: giây sai → 400; tên sai → 400; chưa có video ① → 404; ffmpeg lỗi → 500 kèm lời.
        self.assertEqual(self.c.get("/thumb/khung", params={"base": A, "giay": "abc"}).status_code, 400)
        self.assertEqual(self.c.get("/thumb/khung", params={"base": "../x", "giay": "1"}).status_code, 400)
        self.assertEqual(self.c.get("/thumb/khung", params={"base": "Phim C/Phim C_x0.8", "giay": "1"}).status_code, 404)
        with patch.object(sv, "_lay_khung", lambda *a: "quá cuối video"):
            r = self.c.get("/thumb/khung", params={"base": A, "giay": "9999"})
        self.assertEqual(r.status_code, 500)
        self.assertIn("quá cuối video", r.text)

    def test_lay_khung_gui_giay_va_zoom(self):
        self.caidat.write_text(json.dumps({"kieusub": "hopbo", "zoom": "20", "zoom_y": "-40"}), encoding="utf-8")
        r = self.c.post("/thumb", data={"base": A, "giay": "123.456", "force": "1"}, headers={"hx-request": "true"})
        self.assertIn("khung hình ở giây 123.5", self._nhan(r))
        argv = self.xep[0][1][0].argv
        self.assertEqual(argv[argv.index("--giay") + 1], "123.46")
        self.assertEqual(argv[argv.index("--zoom") + 1], "20")
        self.assertIn("--zoom-y=-40", argv)
        self.assertIn("--force", argv)
        r = self.c.post("/thumb", data={"base": A, "giay": "abc"}, headers={"hx-request": "true"})
        self.assertIn("không hợp lệ", self._nhan(r))
        self.assertEqual(len(self.xep), 1)

    def test_tao_thumb_xep_dung_goc(self):
        r = self.c.post("/thumb", data={"base": B}, headers={"hx-request": "true"})
        self.assertIn("Đã xếp: 🖼 Thumbnail — Phim B_x0.8", self._nhan(r))
        self.assertEqual(len(self.xep), 1)
        ten, buoc = self.xep[0]
        self.assertEqual(len(buoc), 1)
        self.assertTrue(buoc[0].label.startswith("🖼"))
        self.assertIn("thumbnail_video.py", " ".join(buoc[0].argv))
        self.assertEqual(buoc[0].argv[buoc[0].argv.index("--base") + 1], B)
        self.assertNotIn("--force", buoc[0].argv)
        self.assertNotIn("--giay", buoc[0].argv)           # không gửi giây → script tự chọn
        self.assertNotIn("--zoom", " ".join(buoc[0].argv))  # cài đặt không phóng
        r = self.c.post("/thumb", data={"base": A, "force": "1"}, headers={"hx-request": "true"})
        self.assertIn("--force", self.xep[1][1][0].argv)

    def test_dang_ve_thi_o_hien_dang_ve_va_khong_mo(self):
        self.tt["current"] = _viec(f"🖼 Thumbnail — Phim A_x0.8", ["🖼 Vẽ thumbnail"])
        a = self._hang("Phim A_x0.8")
        self.assertIn("⏳ đang vẽ", a)
        self.assertNotIn(">👁 Xem</button>", a)
        r = self.c.post("/mo-thumb", data={"base": A}, headers={"hx-request": "true"})
        self.assertIn("đang vẽ lại", self._nhan(r))
        self.assertEqual(self.mo, [])
        self.tt["current"] = None
        self.tt["pending"] = [_viec(f"🖼 Thumbnail — Phim B_x0.8", ["🖼 Vẽ thumbnail"])]
        self.assertIn("⏳ đã xếp", self._hang("Phim B_x0.8"))

    def test_xem_mo_dung_anh(self):
        r = self.c.post("/mo-thumb", data={"base": A}, headers={"hx-request": "true"})
        self.assertIn("Đã mở Phim A_x0.8_thumb.jpg", self._nhan(r))
        self.assertEqual(self.mo, [self.out / "Phim A" / "Phim A_x0.8_thumb.jpg"])
        r = self.c.post("/mo-thumb", data={"base": B}, headers={"hx-request": "true"})
        self.assertIn("chưa có thumbnail", self._nhan(r))
        r = self.c.post("/mo-thumb", data={"base": "../x"}, headers={"hx-request": "true"})
        self.assertIn("Tên không hợp lệ", self._nhan(r))


if __name__ == "__main__":
    unittest.main()
