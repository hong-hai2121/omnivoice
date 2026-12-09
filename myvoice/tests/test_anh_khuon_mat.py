# -*- coding: utf-8 -*-
"""Dò mặt mèo để cắt ảnh thumbnail quanh mặt (09/12/2026, user duyệt "hướng 1").
Phần hình học + gộp hộp + rơi về mặc định kiểm KHÔNG cần model/ảnh thật. Phần dò thật
chỉ chạy khi có ảnh trong myvoice/Anh (gitignore) và có cv2 — không thì bỏ qua."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageOps

REPO = Path(__file__).resolve().parents[2]
for _p in (str(REPO), str(REPO / "myvoice" / "YOUTUBE")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import anh_khuon_mat as km  # noqa: E402
import dien_tieu_de_thumbnail as r  # noqa: E402


class HinhHocTests(unittest.TestCase):
    def test_centering_neo_giua_khong_doi(self):
        self.assertEqual(km.centering_cho((0.5, 0.5), (1280, 800), (600, 900)), (0.5, 0.5))

    def test_centering_anh_ngang_vao_khung_dung_theo_neo_x(self):
        # Ảnh 1280×800 vào khung 600×900: scale theo chiều cao → cửa sổ rộng 533 px,
        # neo ở x = 0,8 (mèo bên phải) → cửa sổ dời sang phải.
        cx, cy = km.centering_cho((0.8, 0.5), (1280, 800), (600, 900))
        self.assertGreater(cx, 0.9)
        self.assertEqual(cy, 0.5)              # trục dọc không bị cắt
        # kẹp biên: neo sát mép → 1.0, không vượt
        self.assertEqual(km.centering_cho((0.99, 0.5), (1280, 800), (600, 900))[0], 1.0)
        self.assertEqual(km.centering_cho((0.01, 0.5), (1280, 800), (600, 900))[0], 0.0)

    def test_centering_khop_voi_imageops_fit(self):
        # Điểm neo (sau khi fit) phải nằm đúng giữa khung theo trục bị cắt.
        W, H = 1600, 900
        img = Image.new("RGB", (W, H), (0, 0, 0))
        from PIL import ImageDraw
        ImageDraw.Draw(img).rectangle((1180, 430, 1220, 470), fill=(255, 0, 0))   # ô đỏ = "mặt" tại fx=0.75
        khung = (300, 600)
        c = km.centering_cho((1200 / W, 450 / H), (W, H), khung)
        out = ImageOps.fit(img, khung, centering=c)
        px = [x for x in range(khung[0]) for y in range(khung[1]) if out.getpixel((x, y))[0] > 128]
        self.assertTrue(px, "mất ô đỏ sau khi cắt")
        self.assertAlmostEqual(sum(px) / len(px), khung[0] / 2, delta=3)

    def test_gop_hop_va_phieu(self):
        hops = [(100, 100, 200, 200), (105, 98, 198, 205), (900, 50, 60, 60)]
        gop = km.gop_hop(hops)
        self.assertEqual(len(gop), 2)
        self.assertEqual(gop[0], ((105, 98, 198, 205), 2))      # cụm 2 phiếu, đại diện = hộp diện tích lớn nhất
        self.assertEqual(gop[1], ((900, 50, 60, 60), 1))

    def test_tam_trong(self):
        self.assertTrue(km.tam_trong((10, 10, 20, 20), (0, 0, 100, 100)))
        self.assertFalse(km.tam_trong((95, 95, 20, 20), (0, 0, 100, 100)))


class RoiVeMacDinhTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="khuonmat_"))
        self._c = patch.object(km, "CACHE_FILE", self.tmp / "cache.json")
        self._c.start()

    def tearDown(self):
        self._c.stop()

    def test_anh_khong_co_meo_ve_mac_dinh_va_cache(self):
        p = self.tmp / "trong.png"
        Image.new("RGB", (640, 480), (200, 200, 200)).save(p)
        kq = km.phan_tich(p)
        self.assertEqual(kq["nguon"], "macdinh")
        self.assertEqual(kq["neo"], km.NEO_MAC_DINH)
        self.assertEqual(kq["kich_thuoc"], (640, 480))
        self.assertTrue((self.tmp / "cache.json").exists())
        # lần 2 lấy từ cache (không gọi cv2)
        with patch.object(km, "tim_than_meo", side_effect=AssertionError("phải dùng cache")):
            self.assertEqual(km.phan_tich(p)["neo"], km.NEO_MAC_DINH)

    def test_file_hong_khong_nem(self):
        p = self.tmp / "hong.jpg"
        p.write_bytes(b"xx")
        self.assertEqual(km.phan_tich(p)["nguon"], "macdinh")
        self.assertEqual(km.centering_cho_anh(p, (300, 600)), (0.5, 0.35))

    def test_renderer_photo_centering_loi_ve_mac_dinh(self):
        with patch.object(km, "centering_cho_anh", side_effect=RuntimeError("hỏng")):
            self.assertEqual(r.photo_centering(Path("x.jpg"), (300, 600), (0.5, 0.4)), (0.5, 0.4))
        with patch.object(r, "SMART_CROP", False):
            self.assertEqual(r.photo_centering(Path("x.jpg"), (300, 600), (0.5, 0.5)), (0.5, 0.5))


@unittest.skipUnless(list((REPO / "myvoice" / "Anh").glob("pixabay_*.jpg")), "không có ảnh Pixabay trong Anh/")
class AnhThatTests(unittest.TestCase):
    def test_moi_anh_that_deu_tra_neo_hop_le(self):
        for p in sorted((REPO / "myvoice" / "Anh").glob("pixabay_*.jpg"))[:6]:
            kq = km.phan_tich(p, dung_cache=False)
            fx, fy = kq["neo"]
            self.assertTrue(0 <= fx <= 1 and 0 <= fy <= 1, (p.name, kq))
            self.assertIn(kq["nguon"], ("mat", "than", "macdinh"))


if __name__ == "__main__":
    unittest.main()
