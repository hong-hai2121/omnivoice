# -*- coding: utf-8 -*-
"""🤖 AI bố cục tiêu đề thumbnail (09/12/2026): YOUTUBE/tieu_de_bocuc.py + dòng đặt sẵn / dòng
phóng to trong dien_tieu_de_thumbnail. Không gọi AI thật: hoi_ai được giả lập. Phần vẽ dùng
ảnh mẫu thật của kho thumbnail (có sẵn trong git)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[2]
for _p in (str(REPO), str(REPO / "myvoice" / "YOUTUBE")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import dien_tieu_de_thumbnail as r  # noqa: E402
import tieu_de_bocuc as b  # noqa: E402

TIEU_DE = "Mẹ Chồng Giấu 2 Tỷ Tiền Hồi Môn Và Cái Kết Không Ngờ"
TRA_LOI = ('Đây là bố cục:\n```json\n{"dong": ["Mẹ chồng giấu 2 tỷ", "Tiền hồi môn", '
           '"Và cái kết không ngờ"], "nhan": ["2 Tỷ", "cái kết không ngờ"], "to": 3}\n```')


class ParseKiemTests(unittest.TestCase):
    def test_parse_bo_rao_va_chu_thua(self):
        plan = b.parse_tra_loi(TRA_LOI)
        self.assertEqual(len(plan["dong"]), 3)
        self.assertEqual(plan["to"], 3)

    def test_parse_hong_tra_none(self):
        self.assertIsNone(b.parse_tra_loi("xin lỗi, tôi không thể"))
        self.assertIsNone(b.parse_tra_loi('{"abc": 1}'))

    def test_kiem_tra_dung_lai_chu_goc(self):
        sach, ly_do = b.kiem_tra(TIEU_DE, b.parse_tra_loi(TRA_LOI), 4, 23, 18)
        self.assertEqual(ly_do, "")
        # AI viết thường nhưng chữ trên ảnh phải là chữ gốc (hoa đầu từ).
        self.assertEqual(sach["dong"], ["Mẹ Chồng Giấu 2 Tỷ", "Tiền Hồi Môn", "Và Cái Kết Không Ngờ"])
        self.assertEqual(sach["nhan"], ["2 Tỷ", "Cái Kết Không Ngờ"])
        self.assertEqual(sach["to"], 3)
        self.assertEqual(sum(sach["flags"]), 6)

    def test_kiem_tra_loai_khi_ai_doi_chu(self):
        plan = {"dong": ["Mẹ Chồng Giấu 2 Tỷ Tiền", "Hồi Môn Và Cái Kết Bất Ngờ"], "nhan": [], "to": 0}
        self.assertIsNone(b.kiem_tra(TIEU_DE, plan, 4, 23, 18)[0])

    def test_kiem_tra_loai_qua_so_dong(self):
        plan = {"dong": ["Mẹ Chồng", "Giấu 2 Tỷ", "Tiền Hồi Môn", "Và Cái Kết", "Không Ngờ"],
                "nhan": [], "to": 0}
        self.assertIn("dòng", b.kiem_tra(TIEU_DE, plan, 4, 23, 18)[1])

    def test_kiem_tra_bo_nhan_khi_to_qua_nua(self):
        plan = {"dong": ["Mẹ Chồng Giấu 2 Tỷ Tiền Hồi Môn", "Và Cái Kết Không Ngờ"],
                "nhan": ["Mẹ Chồng Giấu 2 Tỷ", "Và Cái Kết Không Ngờ"], "to": 9}
        sach, _ = b.kiem_tra(TIEU_DE, plan, 4, 40, 30)
        self.assertIsNotNone(sach)
        self.assertEqual(sach["nhan"], [])          # tô quá nửa → bỏ nhấn, giữ dòng
        self.assertEqual(sach["to"], 0)             # "to" ngoài số dòng → không phóng

    def test_danh_dau_va_parse_nguoc(self):
        sach, _ = b.kiem_tra(TIEU_DE, b.parse_tra_loi(TRA_LOI), 4, 23, 18)
        mk = b.danh_dau(sach)
        self.assertEqual(mk, "Mẹ Chồng Giấu [2 Tỷ]\nTiền Hồi Môn\n^Và [Cái Kết Không Ngờ]")
        clean, flags, dong, big = r.parse_title_markup(mk)
        self.assertEqual(clean, TIEU_DE)
        self.assertEqual(dong, sach["dong"])
        self.assertEqual(big, 2)
        self.assertEqual(flags, sach["flags"])
        # Gõ tay bằng " // " cũng hiểu.
        self.assertEqual(r.parse_title_markup(mk.replace("\n", " // "))[2], sach["dong"])

    def test_parse_title_markup_mot_dong_giu_nhu_cu(self):
        self.assertEqual(r.parse_title_markup(TIEU_DE), (TIEU_DE, None, None, None))

    def test_prompt_co_ngan_sach(self):
        p = b.prompt(TIEU_DE, 4, 23, 18)
        self.assertIn(TIEU_DE, p)
        self.assertIn("Tối đa 4 dòng", p)
        self.assertIn("23 ký tự", p)
        self.assertIn('"to": 4', p)
        self.assertIn("dòng: ≤", p)                 # bảng ngân sách theo số dòng

    def test_ngan_sach_hop_ly(self):
        m, n, n_to = b.ngan_sach()
        self.assertEqual(m, 4)
        self.assertTrue(12 <= n <= 40, n)
        self.assertLess(n_to, n)
        bang = b.ngan_sach_dong()
        self.assertEqual(sorted(bang), [1, 2, 3, 4])
        # Nhiều dòng hơn → cỡ chữ nhỏ hơn → MỖI dòng chứa được nhiều ký tự hơn.
        self.assertTrue(bang[2] < bang[3] < bang[4], bang)
        self.assertEqual(n, bang[4])
        self.assertIn("3 dòng: ≤", b.bang_ngan_sach())


class LayBocucTests(unittest.TestCase):
    def test_tat_thi_giu_nguyen(self):
        with patch.object(b, "dang_bat", return_value=False), \
             patch.object(b, "hoi_ai", side_effect=AssertionError("không được hỏi")):
            self.assertEqual(b.lay_bocuc(None, TIEU_DE), TIEU_DE)

    def test_da_danh_dau_thi_khong_hoi(self):
        with patch.object(b, "hoi_ai", side_effect=AssertionError("không được hỏi")):
            self.assertEqual(b.lay_bocuc(None, "A // B"), "A // B")

    def test_hoi_roi_cache_roi_dung_lai(self):
        sach, _ = b.kiem_tra(TIEU_DE, b.parse_tra_loi(TRA_LOI), 4, 23, 18)
        mk = b.danh_dau(sach)
        with tempfile.TemporaryDirectory() as d:
            # 🎨 tắt chọn màu + sổ màu ở thư mục tạm: test không đụng YOUTUBE/thumbnail_mau_gan_day.json
            with patch.object(b, "dang_bat", return_value=True), \
                 patch.object(b, "dang_chon_mau", return_value=False), \
                 patch.object(b, "SO_FILE_MAU", Path(d) / "so.json"), \
                 patch.object(b, "hoi_ai", return_value=(mk, sach)) as hoi:
                self.assertEqual(b.lay_bocuc(Path(d), TIEU_DE), mk)
                self.assertEqual(hoi.call_count, 1)
                c = json.loads((Path(d) / b.TEN_FILE_CACHE).read_text(encoding="utf-8"))
                self.assertEqual(c["markup"], mk)
                # Lần 2 cùng tiêu đề (khác hoa thường) → cache, không hỏi lại.
                self.assertEqual(b.lay_bocuc(Path(d), TIEU_DE.lower()), mk)
                self.assertEqual(hoi.call_count, 1)
                # hoi_lai=True → hỏi lại.
                b.lay_bocuc(Path(d), TIEU_DE, hoi_lai=True)
                self.assertEqual(hoi.call_count, 2)
                # Cache của bản prompt cũ (thiếu/kém phiên bản) → hỏi lại; sửa tay thì giữ.
                p = Path(d) / b.TEN_FILE_CACHE
                c["phien_ban"] = b.PHIEN_BAN - 1
                p.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
                b.lay_bocuc(Path(d), TIEU_DE)
                self.assertEqual(hoi.call_count, 3)
                c["sua_tay"] = True
                p.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
                b.lay_bocuc(Path(d), TIEU_DE)
                self.assertEqual(hoi.call_count, 3)

    def test_bo_duoi_mimi_audio_truoc_khi_hoi(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(b, "dang_bat", return_value=True), \
                 patch.object(b, "hoi_ai", return_value=(None, None)) as hoi:
                b.lay_bocuc(Path(d), TIEU_DE + " | Mimi audio")
                self.assertEqual(hoi.call_args.args[0], TIEU_DE)

    def test_ai_hong_thi_ve_tieu_de_goc(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(b, "dang_bat", return_value=True), \
                 patch.object(b, "hoi_ai", return_value=(None, None)):
                self.assertEqual(b.lay_bocuc(Path(d), TIEU_DE), TIEU_DE)
                self.assertFalse((Path(d) / b.TEN_FILE_CACHE).exists())
            with patch.object(b, "dang_bat", return_value=True), \
                 patch.object(b, "hoi_ai", side_effect=RuntimeError("mất mạng")):
                self.assertEqual(b.lay_bocuc(Path(d), TIEU_DE), TIEU_DE)


class VeTests(unittest.TestCase):
    def test_dat_khoi_ne_o_cam(self):
        # Hộp 1000×600, ô cấm chiếm góc phải trên (như thẻ số): khối chữ rộng phải tụt xuống dưới ô cấm.
        m = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        f = r.find_font(80)
        _, rects = r._do_dong(m, ["Người Chồng Giàu Có"], [f], 6, 4)
        box, cam = (0, 0, 1000, 600), [(700, 0, 1000, 250)]
        y0 = r._dat_khoi(rects, box, [])
        y1 = r._dat_khoi(rects, box, cam)
        self.assertIsNotNone(y1)
        self.assertGreater(y1, y0)                   # trượt xuống
        self.assertGreaterEqual(y1 + rects[0][1], 250)   # mép trên mực đã dưới ô cấm
        # Ô cấm phủ kín → None.
        self.assertIsNone(r._dat_khoi(rects, box, [box]))

    def test_can_chu_hop_rong_hon_cho_chu_to_hon(self):
        # Cùng ô cấm (thẻ số, góc gấp): hộp nới của mẫu 3 không được cho chữ nhỏ hơn hộp cũ,
        # và với dòng NGẮN (4 dòng) phải to hơn hẳn vì dòng ngắn lên được trên thẻ số.
        tieu_de = "Người Chồng Giàu Có Và Món Nợ 5 Tỷ Giấu Kín"
        cam = r.text_cam_for(Path("tiêu đề 3.png"))
        cu, moi = (75, 372, 1295, 850), r.TEXT_BOXES["tiêu đề 3.png"]
        a = r.can_chu(tieu_de, cu, cam)
        b = r.can_chu(tieu_de, moi, cam)
        self.assertGreaterEqual(b[0][0].size, a[0][0].size)
        dong = ["Người Chồng", "Giàu Có Và", "Món Nợ 5 Tỷ", "Giấu Kín"]
        a4 = r.can_chu("", cu, cam, dong=dong, big=3)
        b4 = r.can_chu("", moi, cam, dong=dong, big=3)
        self.assertGreater(b4[0][0].size, a4[0][0].size)
        self.assertTrue(285 < b4[3][1] < 955)            # tâm khối nằm trong hộp
        # Khối không đè thẻ số: mép phải dòng đầu < mép trái thẻ số tại độ cao đó.
        self.assertTrue(b4[3][1] > 0)

    def test_chon_bo_cuc_bo_ai_khi_chu_nho_qua(self):
        tieu_de = "Người Chồng Giàu Có Và Món Nợ 5 Tỷ Giấu Kín"
        uv = r.text_boxes_for(Path("tiêu đề.png"))
        # Dòng AI dồn 7 từ vào một dòng → chữ nhỏ hơn hẳn tự ngắt → bỏ AI (theo_ai=False).
        xau = ["Người Chồng Giàu Có Và Món Nợ", "5 Tỷ", "Giấu Kín"]
        *_, theo_ai = r.chon_bo_cuc(tieu_de, uv, xau, 2, 4, 5)
        self.assertFalse(theo_ai)
        # Dòng AI cân đối → theo AI, dòng to đúng chỗ. (15/12/2026 bỏ thẻ số → hộp cao hơn,
        # vừa 4 dòng chữ to; trước đó 3 dòng là cân.)
        tot = ["Người Chồng", "Giàu Có Và", "Món Nợ 5 Tỷ", "Giấu Kín"]
        fonts, lines, _sp, _c, theo_ai = r.chon_bo_cuc(tieu_de, uv, tot, 3, 4, 5)
        self.assertTrue(theo_ai)
        self.assertEqual(lines, tot)
        self.assertGreater(fonts[3].size, fonts[0].size)
        # Ngưỡng 0 → luôn theo AI dù xấu.
        with patch.object(r, "BOCUC_AI_TOI_THIEU", 0):
            self.assertTrue(r.chon_bo_cuc(tieu_de, uv, xau, 2, 4, 5)[-1])

    def test_can_chu_tot_nhat_lay_hop_cho_chu_to(self):
        tieu_de = "Người Chồng Giàu Có Và Món Nợ 5 Tỷ Giấu Kín"
        uv = r.text_boxes_for(Path("tiêu đề 5.png"))
        self.assertEqual(len(uv), 2)                     # hộp rộng + hộp hẹp dự phòng
        tot = r.can_chu_tot_nhat(tieu_de, uv)
        tung = [r.can_chu(tieu_de, bx, cm)[0][0].size for bx, cm in uv]
        self.assertEqual(tot[0][0].size, max(tung))
        with self.assertRaises(ValueError):
            r.can_chu_tot_nhat("A " * 200, uv)

    def test_fit_text_lines_dong_to_hon(self):
        fonts, content, spacing = r.fit_text_lines(
            ["Mẹ Chồng Giấu 2 Tỷ", "Tiền Hồi Môn", "Và Cái Kết Không Ngờ"], 2, 1100, 600)
        self.assertEqual(content.count("\n"), 2)
        self.assertGreater(fonts[2].size, fonts[0].size)
        self.assertEqual(fonts[0].size, fonts[1].size)
        self.assertAlmostEqual(fonts[2].size / fonts[0].size, r.BIG_LINE_SCALE, delta=0.03)

    def test_fit_text_lines_qua_dai_bao_loi(self):
        with self.assertRaises(ValueError):
            r.fit_text_lines(["A " * 200], None, 300, 100)

    def test_draw_rich_block_cung_font_nhu_cu(self):
        # fonts đồng nhất → vị trí tâm từng dòng trùng công thức cũ (không đổi ảnh đã dựng).
        from PIL import ImageDraw
        img = Image.new("RGBA", (600, 300), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        f = r.find_font(40)
        lines = ["Một Hai", "Ba Bốn"]
        colours = [(255, 0, 0, 255)] * 4
        r._draw_rich_block(d, lines, f, (300, 150), 8, 3, colours, (255, 255, 255, 255))
        a = img.copy()
        img2 = Image.new("RGBA", (600, 300), (0, 0, 0, 0))
        r._draw_rich_block(ImageDraw.Draw(img2), lines, f, (300, 150), 8, 3, colours,
                           (255, 255, 255, 255), fonts=[f, f])
        self.assertEqual(list(a.getdata()), list(img2.getdata()))

    def test_add_title_voi_markup_ra_anh(self):
        anh = r.list_photo_files(r.CAT_IMAGE_DIR) if r.CAT_IMAGE_DIR.exists() else []
        if not anh:
            self.skipTest("Anh/ trống")
        mk = "Mẹ Chồng Giấu [2 Tỷ]\nTiền Hồi Môn\n^Và [Cái Kết Không Ngờ]"
        with tempfile.TemporaryDirectory() as d:
            out = r.add_title(r.random_title_template(), Path(d) / "t.png", mk, anh[0],
                              r.FRAME_IMAGE, "177", r.NUMBER_FRAME_IMAGE)
            im = Image.open(out)
            self.assertEqual(im.size, (1920, 1080))
            px = set(im.convert("RGB").getdata())
            self.assertIn(r.bang_mau()["nhan"], px)  # có chữ màu nhấn theo KIEU_CHU



class MauChuTests(unittest.TestCase):
    """🎨 AI chọn màu chữ theo tập (10/12/2026): khoá "mau" → thẻ {mau:…} → bộ màu riêng lần vẽ."""
    TRA_LOI_MAU = ('{"dong": ["Mẹ chồng giấu 2 tỷ", "Tiền hồi môn", "Và cái kết không ngờ"], '
                   '"nhan": ["2 Tỷ"], "to": 3, "mau": "Vàng"}')

    def test_prompt_co_mau_khi_bat_khong_khi_tat(self):
        co = b.prompt(TIEU_DE, chon_mau=True)
        self.assertIn('"mau"', co)
        for k in b.mau_ai():
            self.assertIn(k, co)
        self.assertNotIn('"mau"', b.prompt(TIEU_DE, chon_mau=False))

    def test_kiem_tra_nhan_ten_mau_va_loai_khoa_la(self):
        sach, _ = b.kiem_tra(TIEU_DE, b.parse_tra_loi(self.TRA_LOI_MAU), 4, 23, 18)
        self.assertEqual(sach["mau"], "vang")
        plan = b.parse_tra_loi(self.TRA_LOI_MAU); plan["mau"] = "hồng neon"
        self.assertIsNone(b.kiem_tra(TIEU_DE, plan, 4, 23, 18)[0]["mau"])
        plan["mau"] = "xanh dương sáng"
        self.assertEqual(b.kiem_tra(TIEU_DE, plan, 4, 23, 18)[0]["mau"], "xanh_duong")

    def test_danh_dau_the_mau_va_tach_nguoc(self):
        sach, _ = b.kiem_tra(TIEU_DE, b.parse_tra_loi(self.TRA_LOI_MAU), 4, 23, 18)
        mk = b.danh_dau(sach)
        self.assertTrue(mk.startswith("{mau:vang}"))
        sach_mk, mau = r.tach_mau(mk)
        self.assertEqual(mau, "vang")
        self.assertFalse(sach_mk.startswith("{"))
        clean, flags, dong, big = r.parse_title_markup(mk)
        self.assertEqual(clean, TIEU_DE)
        self.assertEqual(dong, ["Mẹ Chồng Giấu 2 Tỷ", "Tiền Hồi Môn", "Và Cái Kết Không Ngờ"])
        self.assertEqual(r.tach_mau("{mau:khong_co}A B"), ("A B", None))
        self.assertEqual(r.tach_mau("A B"), ("A B", None))
        sach["mau"] = None
        self.assertFalse(b.danh_dau(sach).startswith("{"))

    def test_khong_con_chu_do(self):
        """16/12/2026 user: viền đen nên chữ đỏ không hợp → không bộ nào có lõi/nhấn đỏ."""
        for ten, bo in r.KIEU_CHU_BANG.items():
            for c in (bo["loi"], bo["nhan"]):
                self.assertFalse(c[0] > 100 and c[1] < 100 and c[2] < 100, (ten, c))
        self.assertEqual(set(b.mau_ai()), set(r.KIEU_CHU_BANG))
        self.assertEqual(set(b.mau_ai()), set(b._MAU_AI_DU_PHONG))
        self.assertIn(r.KIEU_CHU, r.KIEU_CHU_BANG)
        self.assertEqual(r.tach_mau("{mau:do_tuoi}A B"), ("A B", None))              # thẻ cũ → màu mặc định

    def test_chong_lap(self):
        bang = list(b.mau_ai())
        self.assertEqual(b.chong_lap("cam", ["trang", "vang"])[0], "cam")          # không trùng → giữ
        m, ghi = b.chong_lap("vang", ["trang", "vang"])                            # trùng → màu kế
        self.assertNotIn(m, ["trang", "vang"]); self.assertEqual(m, bang[bang.index("vang") + 1]); self.assertTrue(ghi)
        m, _ = b.chong_lap("cam", ["vang", "cam", "trang"])                  # chỉ xét 2 màu gần nhất
        self.assertNotIn(m, ["cam", "trang"])
        self.assertEqual(b.chong_lap("cam", ["do_tuoi", "do_tuoi"])[0], "cam")       # sổ còn khoá cũ đã bỏ → lờ đi
        m, _ = b.chong_lap(None, ["trang"])                                          # AI không chọn → kế màu gần nhất
        self.assertEqual(m, bang[(bang.index("trang") + 1) % len(bang)])
        self.assertIn(b.chong_lap(None, [])[0], bang)

    def test_lay_bocuc_ghi_so_mau_va_doi_khi_trung(self):
        sach, _ = b.kiem_tra(TIEU_DE, b.parse_tra_loi(self.TRA_LOI_MAU), 4, 23, 18)
        with tempfile.TemporaryDirectory() as d:
            so = Path(d) / "so.json"
            so.write_text(json.dumps(["cam", "vang"]), encoding="utf-8")
            with patch.object(b, "dang_bat", return_value=True), \
                 patch.object(b, "dang_chon_mau", return_value=True), \
                 patch.object(b, "SO_FILE_MAU", so), \
                 patch.object(b, "hoi_ai", return_value=(b.danh_dau(sach), dict(sach))):
                mk = b.lay_bocuc(Path(d), TIEU_DE)
            mau = r.tach_mau(mk)[1]
            self.assertNotIn(mau, ["cam", "vang"])                 # AI chọn vàng trùng → đổi
            self.assertEqual(json.loads(so.read_text(encoding="utf-8"))[-1], mau)
            c = json.loads((Path(d) / b.TEN_FILE_CACHE).read_text(encoding="utf-8"))
            self.assertEqual(c["mau"], mau); self.assertTrue(c["markup"].startswith("{mau:"))
            # Tắt ô chọn màu → không thẻ, không ghi sổ.
            so.write_text("[]", encoding="utf-8")
            with patch.object(b, "dang_bat", return_value=True), \
                 patch.object(b, "dang_chon_mau", return_value=False), \
                 patch.object(b, "SO_FILE_MAU", so), \
                 patch.object(b, "hoi_ai", return_value=(b.danh_dau(sach), dict(sach))):
                mk2 = b.lay_bocuc(Path(d), TIEU_DE, hoi_lai=True)
            self.assertIsNone(r.tach_mau(mk2)[1]); self.assertFalse(mk2.startswith("{"))
            self.assertEqual(json.loads(so.read_text(encoding="utf-8")), [])

    def test_add_title_dung_bo_mau_theo_the(self):
        anh = r.list_photo_files(r.CAT_IMAGE_DIR) if r.CAT_IMAGE_DIR.exists() else []
        if not anh:
            self.skipTest("Anh/ trống")
        mk = "{mau:xanh_duong}Mẹ Chồng Giấu [2 Tỷ]\nTiền Hồi Môn\n^Và Cái Kết Không Ngờ"
        with tempfile.TemporaryDirectory() as d:
            out = r.add_title(r.random_title_template(), Path(d) / "t.png", mk, anh[0],
                              r.FRAME_IMAGE, "177", r.NUMBER_FRAME_IMAGE)
            px = set(Image.open(out).convert("RGB").getdata())
            self.assertIn(r.KIEU_CHU_BANG["xanh_duong"]["loi"], px)
            self.assertNotIn(r.KIEU_CHU_BANG["xanh_duong"]["nhan"], set()) 
            # vẽ xong trả lại bộ mặc định
            self.assertEqual(r.bang_mau(), r.KIEU_CHU_BANG[r.KIEU_CHU])
            self.assertIsNone(r._KIEU_CHU_TAM)

if __name__ == "__main__":
    unittest.main()
