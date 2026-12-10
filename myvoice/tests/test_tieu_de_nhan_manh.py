# -*- coding: utf-8 -*-
"""Màu NHẤN MẠNH trong tiêu đề thumbnail (09/12/2026 — user: "tiêu đề chữ tôi muốn sửa lại
là nó đổi màu chữ kiểu nhấn mạnh"). Kiểm parse dấu tay *từ* / [cụm], luật tự chọn (từ có
chữ số + dòng cuối), và vẽ thật ra ảnh nhỏ: có pixel màu cam đỏ lẫn đỏ rượu. Không mạng."""
import sys
import unittest
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
for _p in (str(REPO), str(REPO / "myvoice" / "YOUTUBE")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import dien_tieu_de_thumbnail as r  # noqa: E402


class ParseTests(unittest.TestCase):
    def test_khong_dau_tra_none(self):
        self.assertEqual(r.parse_emphasis("Mẹ Chồng Giấu 2 Tỷ"), ("Mẹ Chồng Giấu 2 Tỷ", None))

    def test_dau_sao_va_ngoac(self):
        clean, flags = r.parse_emphasis("Mẹ Chồng Giấu *2 Tỷ* Và [Cái Kết Không Ngờ]")
        self.assertEqual(clean, "Mẹ Chồng Giấu 2 Tỷ Và Cái Kết Không Ngờ")
        self.assertEqual(flags, [False, False, False, True, True, False, True, True, True, True])

    def test_tu_chon_so_va_dong_cuoi(self):
        lines = ["Bữa Tiệc Toàn", "Ngỗng 388 Tệ Và", "Sự Thật Đau Đớn"]
        flags = r.emphasis_flags(lines)
        words = " ".join(lines).split()
        nhan = [w for w, f in zip(words, flags) if f]
        self.assertEqual(nhan, ["388", "Sự", "Thật", "Đau", "Đớn"])

    def test_mot_dong_chi_nhan_so(self):
        self.assertEqual(r.emphasis_flags(["Cô Dâu 18 Tuổi"]), [False, False, True, False])

    def test_co_tay_dung_so_tu_thi_uu_tien(self):
        lines = ["A B", "C D"]
        self.assertEqual(r.emphasis_flags(lines, [True, False, False, False]), [True, False, False, False])
        # sai số từ → bỏ qua, về tự chọn (dòng cuối)
        self.assertEqual(r.emphasis_flags(lines, [True]), [False, False, True, True])


class DrawTests(unittest.TestCase):
    def _mau_co(self, img, mau, tol=18):
        px = img.convert("RGB").getdata()
        return any(all(abs(a - b) <= tol for a, b in zip(p, mau)) for p in px)

    def test_ve_hai_mau(self):
        layer = Image.new("RGBA", (900, 400), (0, 0, 0, 0))
        font, content, spacing = r.fit_text("Bữa Tiệc 388 Tệ Và Sự Thật", 880, 380, 3)
        r.draw_title_text(layer, content, font, (450, 200), spacing, 1.0)
        self.assertTrue(self._mau_co(layer, r.bang_mau()["loi"]), "thiếu chữ màu lõi (KIEU_CHU)")
        self.assertTrue(self._mau_co(layer, r.bang_mau()["nhan"]), "thiếu chữ màu nhấn (KIEU_CHU)")

    def test_ve_doc_hai_mau(self):
        layer = Image.new("RGBA", (900, 700), (0, 0, 0, 0))
        font, content, spacing, stroke = r._fit_vertical_title("Mẹ Chồng Giấu 2 Tỷ Và Cái Kết", 880, 680, 4)
        r._draw_vertical_title(layer, content, font, (450, 350), spacing, stroke)
        self.assertTrue(self._mau_co(layer, r.bang_mau()["loi"]))
        self.assertTrue(self._mau_co(layer, r.bang_mau()["nhan"]))

    def test_khoi_chu_khong_tran_hop(self):
        # Bố cục từng từ phải nằm trong hộp mà fit_text đã đo (cùng công thức dòng của Pillow).
        w, h = 1000, 500
        layer = Image.new("RGBA", (w + 200, h + 200), (0, 0, 0, 0))
        font, content, spacing = r.fit_text("Bữa Tiệc Toàn Ngỗng 388 Tệ Và Sự Thật Đau Đớn", w, h, 4)
        r.draw_title_text(layer, content, font, (100 + w // 2, 100 + h // 2), spacing, 1.0)
        bbox = layer.getchannel("A").getbbox()
        self.assertGreaterEqual(bbox[0], 100 - 12)
        self.assertGreaterEqual(bbox[1], 100 - 12)
        self.assertLessEqual(bbox[2], 100 + w + 12)
        self.assertLessEqual(bbox[3], 100 + h + 12)


if __name__ == "__main__":
    unittest.main()
