# -*- coding: utf-8 -*-
"""🌐 Ảnh mèo thumbnail từ Pixabay (09/12/2026 — user: "kết nối api của pixabay.com để lấy
ảnh mèo làm ảnh thumbnail"). Kiểm YOUTUBE/anh_pixabay.py + renderer.chon_anh_thumbnail
KHÔNG ra mạng: requests.get được giả, file cấu hình/sổ/cache/kho Anh trỏ vào thư mục tạm.
Key trong test là chuỗi giả."""
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
for _p in (str(REPO), str(REPO / "myvoice" / "scripts"), str(REPO / "myvoice" / "YOUTUBE")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import anh_pixabay as ap  # noqa: E402
import dien_tieu_de_thumbnail as renderer  # noqa: E402

KEY = "KEY-TEST-0000-1111"


def _png_bytes(w=1300, h=900):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 120, 160)).save(buf, format="PNG")
    return buf.getvalue()


class _Resp:
    def __init__(self, status=200, data=None, body=b"", text=""):
        self.status_code = status
        self._data = data
        self._body = body
        self.text = text

    def json(self):
        if self._data is None:
            raise ValueError("no json")
        return self._data

    def iter_content(self, n):
        yield self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _hits(ids):
    return [{"id": i, "largeImageURL": f"https://cdn.test/{i}_1280.png", "webformatURL": "",
             "imageWidth": 1300, "imageHeight": 900, "user": "u", "pageURL": "", "tags": "cat"}
            for i in ids]


class PixabayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pixabay_"))
        self.anh = self.tmp / "Anh"
        self.anh.mkdir()
        self._ps = [
            patch.object(ap, "CAU_HINH_FILE", self.tmp / "pixabay.json"),
            patch.object(ap, "DA_DUNG_FILE", self.tmp / "da_dung.json"),
            patch.object(ap, "CACHE_FILE", self.tmp / "cache.json"),
            patch.object(ap, "ANH_DIR", self.anh),
            patch.object(renderer, "CAT_IMAGE_DIR", self.anh),
        ]
        for p in self._ps:
            p.start()
        ap.luu_cau_hinh(bat=True, api_key=KEY, q="cat", per_page=3)
        self.calls = []

    def tearDown(self):
        for p in self._ps:
            p.stop()

    def _fake_get(self, ids, total=None, img=None):
        img = _png_bytes() if img is None else img

        def get(url, params=None, timeout=None, stream=False):
            self.calls.append((url, dict(params or {})))
            if url == ap.API_URL:
                self.assertEqual(params["key"], KEY)
                page = int(params["page"])
                per = int(params["per_page"])
                chunk = ids[(page - 1) * per: page * per]
                return _Resp(200, {"total": total or len(ids), "totalHits": total or len(ids),
                                   "hits": _hits(chunk)})
            return _Resp(200, body=img)
        return get

    # ── cấu hình ──
    def test_cau_hinh_mac_dinh_va_san_sang(self):
        ap.CAU_HINH_FILE.unlink()
        cfg = ap.doc_cau_hinh()
        self.assertEqual(cfg["q"], "cat")
        self.assertFalse(ap.san_sang(cfg))          # không key → không gọi API
        ap.luu_cau_hinh(api_key="abc", bat=False)
        self.assertFalse(ap.san_sang())             # tắt → không gọi
        ap.luu_cau_hinh(bat=True)
        self.assertTrue(ap.san_sang())
        self.assertEqual(ap.key_an("12345678-abcdefghijklmnop"), "1234…mnop")
        self.assertEqual(ap.key_an(""), "(trống)")

    # ── tải ảnh mới, nhớ đã dùng ──
    def test_lay_anh_moi_tai_ve_anh_va_ghi_so(self):
        with patch("requests.get", side_effect=self._fake_get([11, 12, 13])):
            p1 = ap.lay_anh_moi(log=lambda m: None)
            p2 = ap.lay_anh_moi(log=lambda m: None)
            p3 = ap.lay_anh_moi(log=lambda m: None)
        self.assertTrue(p1 and p1.parent == self.anh and p1.name.startswith("pixabay_"))
        self.assertEqual({p1.name, p2.name, p3.name}, {"pixabay_11.png", "pixabay_12.png", "pixabay_13.png"})
        self.assertEqual(ap.doc_da_dung(), {11, 12, 13})
        # Ảnh thật, mở được; không còn file .part
        Image.open(p1).verify()
        self.assertFalse(list(self.anh.glob("*.part")))
        # Trang tìm kiếm chỉ gọi API MỘT lần (cache 24 h), 3 lần còn lại là tải ảnh.
        api_calls = [c for c in self.calls if c[0] == ap.API_URL]
        self.assertEqual(len(api_calls), 1)

    def test_het_anh_thi_dung_lai_tu_dau(self):
        ap.ghi_da_dung({11, 12})
        with patch("requests.get", side_effect=self._fake_get([11, 12])):
            p = ap.lay_anh_moi(log=lambda m: None)
        self.assertIsNotNone(p)
        self.assertEqual(len(ap.doc_da_dung()), 1)   # sổ đã xoá rồi ghi lại 1 ảnh

    def test_chon_hit_bo_anh_da_dung(self):
        hits = _hits([1, 2, 3])
        self.assertEqual(ap.chon_hit(hits, {1, 2})["id"], 3)
        self.assertIsNone(ap.chon_hit(hits, {1, 2, 3}))

    def test_anh_hong_bi_bo_qua(self):
        # Ảnh #21 tải về rác → đánh dấu đã dùng, lấy tiếp #22.
        def get(url, params=None, timeout=None, stream=False):
            if url == ap.API_URL:
                return _Resp(200, {"total": 2, "totalHits": 2, "hits": _hits([21, 22])})
            return _Resp(200, body=b"not an image" if "21_" in url else _png_bytes())
        # chọn ảnh theo id nhỏ nhất để chắc chắn gặp #21 hỏng trước
        with patch("requests.get", side_effect=get), \
                patch.object(ap.random, "choice", side_effect=lambda seq: sorted(seq, key=lambda h: h["id"])[0]):
            p = ap.lay_anh_moi(log=lambda m: None)
        self.assertEqual(p.name, "pixabay_22.png")
        self.assertEqual(ap.doc_da_dung(), {21, 22})
        self.assertFalse((self.anh / "pixabay_21.png").exists())

    def test_key_sai_tra_none_khong_nem(self):
        def get(url, params=None, timeout=None, stream=False):
            return _Resp(400, text="[ERROR 400] Invalid or missing API key")
        with patch("requests.get", side_effect=get):
            self.assertIsNone(ap.lay_anh_moi(log=lambda m: None))
            ok, msg = ap.thu_ket_noi(KEY)
        self.assertFalse(ok)
        self.assertIn("API key", msg)

    def test_thu_ket_noi_ok(self):
        with patch("requests.get", side_effect=self._fake_get([1, 2, 3], total=4321)):
            ok, msg = ap.thu_ket_noi(KEY, "cat")
        self.assertTrue(ok)
        self.assertIn("4321", msg)
        self.assertEqual(self.calls[0][1]["per_page"], 3)

    # ── renderer.chon_anh_thumbnail ──
    def test_chon_anh_thumbnail_uu_tien_pixabay(self):
        with patch("requests.get", side_effect=self._fake_get([31])):
            p = renderer.chon_anh_thumbnail(log=lambda m: None)
        self.assertEqual(p.name, "pixabay_31.png")

    def test_chon_anh_thumbnail_roi_ve_kho_khi_pixabay_loi(self):
        (self.anh / "1.png").write_bytes(_png_bytes(400, 300))
        with patch.object(ap, "goi_api", side_effect=ap.PixabayError("mất mạng")):
            p = renderer.chon_anh_thumbnail(log=lambda m: None)
        self.assertEqual(p.name, "1.png")

    def test_chon_anh_thumbnail_tat_pixabay_dung_kho(self):
        ap.luu_cau_hinh(bat=False)
        Image.new("RGB", (400, 300)).save(self.anh / "2.jpg")
        with patch.object(ap, "goi_api", side_effect=AssertionError("không được gọi API")):
            p = renderer.chon_anh_thumbnail(log=lambda m: None)
        self.assertEqual(p.name, "2.jpg")

    def test_chon_anh_thumbnail_ca_hai_trong(self):
        ap.luu_cau_hinh(bat=False)
        self.assertIsNone(renderer.chon_anh_thumbnail(log=lambda m: None))


if __name__ == "__main__":
    unittest.main()
