# -*- coding: utf-8 -*-
"""📑 SEO bên myvideo (04/12/2026): đề bài có mục HASHTAG + TÊN GỐC tiếng Trung (tra từ
lịch sử nguồn), bóc kết quả (thứ tự mục tuỳ Gemini), gộp _vi.srt từng đoạn khi thiếu bản
cả bài, cột 📑 SEO của bảng Kết quả (📑 Viết SEO · ⏳ · ✔ + 📑 Xem SEO), nút ④ mini + 📋 Link,
và popup _seo.html 3 ô (tiêu đề · mô tả kèm hashtag · từ khoá ≤450) có nút Copy.

Chạy:  venv\\Scripts\\python.exe -m unittest myvoice.tests.test_myvideo_seo
"""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
for _p in ("myvideo", "myvoice/scripts", "."):
    if str(REPO / _p) not in sys.path:
        sys.path.insert(0, str(REPO / _p))
import seo_video as sv  # noqa: E402
with patch.object(threading.Thread, "start", lambda self: None):
    from myvideo.web import server as web  # noqa: E402

TRA_LOI = """TIÊU ĐỀ: Trói Nhầm Lương Duyên Tập Ngoại Truyện: Cặp Song Sinh Ra Mắt
MÔ TẢ:
Ngoại truyện Trói Nhầm Lương Duyên: cặp song sinh Triêu Triêu và Mộ Mộ lần đầu ra mắt.
Cả nhà đón hai bé trong tiếng cười, còn ông bà thì tranh nhau bế.
Xem để biết ai là người được hai bé gọi tên đầu tiên.
Đón xem các tập tiếp theo trên kênh.
HASHTAG: #TroiNhamLuongDuyen #PhimTrungQuoc #NgoaiTruyen #SongSinh #ReviewPhim
THẺ TAG: trói nhầm lương duyên, ngoại truyện, song sinh, phim trung quốc, review phim hay
"""
GOC = "(1-3季)废土黑作坊：从造一级弹开始！！！ — (file: P1-P-1)"
SETTINGS = {"src_history": [
    r"E:\【(1-3季)废土黑作坊：从造一级弹开始！！！\P1-P-1.mp4",
    r"E:\【1-2季】我能复制词条！穿越修仙世界觉醒词条复制系统\P1-1.mp4",
    r"C:\Users\PC\Downloads\_错绑良配第一季250w收藏番外 龙凤胎朝朝暮暮登场啦._哔哩哔哩_bilibili.mp4",
    "https://www.bilibili.com/video/BV1xx411c7mD",
    r"D:\video\khong_ten_trung.mp4",
], "cho_chinh": [r"E:\后土\EP03.mp4"]}


class DeBaiTests(unittest.TestCase):
    def test_de_bai_xin_bon_muc_co_hashtag(self):
        p = sv._prompt("nội dung", "")
        for muc in ("TIÊU ĐỀ:", "MÔ TẢ:", "HASHTAG:", "THẺ TAG:"):
            self.assertIn(muc, p)
        self.assertNotIn("TÊN GỐC", p)                 # không có tên gốc thì không đòi mục đó
        self.assertIn("bốn mục", p)
        self.assertTrue(p.endswith("nội dung"))

    def test_de_bai_co_ten_goc_thi_bam_sat_va_doi_ban_dich(self):
        p = sv._prompt("nội dung", "", GOC)
        self.assertIn(f"«{GOC}»", p)
        self.assertIn("cùng CHỦ ĐỀ với tên gốc", p)
        self.assertIn("KHÔNG đặt tiêu đề khác xa tên gốc", p)
        self.assertIn("TÊN GỐC DỊCH:", p)
        self.assertIn("tám mục", p)
        self.assertLess(p.index("TÊN GỐC DỊCH:"), p.index("TIÊU ĐỀ:"))

    def test_de_bai_nhac_kenh_khi_co(self):
        p = sv._prompt("x", "Hải Cẩu VietSub")
        self.assertIn("Hải Cẩu VietSub", p)
        self.assertIn("KHÔNG ghi tên kênh vào TIÊU ĐỀ", p)
        self.assertIn("bắt buộc có #HaiCauVietSub", p)          # hashtag kênh
        self.assertIn("bắt buộc có \"Hải Cẩu VietSub\"", p)     # từ khoá kênh
        self.assertNotIn("kênh YouTube \"", sv._prompt("x", ""))

    def test_de_bai_tieu_de_ngan_viet_hoa_khong_hai_cham(self):
        # 05/12/2026 — user: ngắn gọn súc tích, Viết Hoa Chữ Cái Đầu, không ':', vừa thumbnail.
        p = sv._prompt("x", "")
        # 16/12/2026 — user: đọc hiểu cho người Việt là quan trọng nhất, không ghép chữ cho đủ luật.
        self.assertIn("NGƯỜI VIỆT ĐỌC MỘT LẦN LÀ HIỂU", p)
        self.assertIn("KHÔNG ghép các cụm từ khoá", p)
        self.assertIn("MỘT câu MỘT vế", p)                   # ngắn gọn cho dễ làm thumbnail
        self.assertIn("25-45 ký tự", p)
        self.assertNotIn("từ khoá chính nằm ở đầu", p)
        self.assertIn("Viết Hoa Chữ Cái Đầu Mỗi Từ", p)
        self.assertIn("KHÔNG dùng dấu hai chấm", p)
        self.assertNotIn("50-90 ký tự", p)
        self.assertIn("viết thành câu tiếng Việt TỰ NHIÊN", sv._prompt("x", "", GOC))


class ChuanTieuDeTests(unittest.TestCase):
    K = "Hải Cẩu VietSub"

    def test_hashtag_kenh(self):
        self.assertEqual(sv.hashtag_kenh("Hải Cẩu VietSub"), "#HaiCauVietSub")
        self.assertEqual(sv.hashtag_kenh("Đọc Truyện Đêm Khuya"), "#DocTruyenDemKhuya")
        self.assertEqual(sv.hashtag_kenh(""), "")

    def test_viet_hoa_bo_hai_cham_noi_kenh(self):
        ngan, du = sv.chuan_tieu_de("Hệ thống thần hào: xuyên thiên kim thật giả & tìm chân tướng.", self.K)
        self.assertEqual(ngan, "Hệ Thống Thần Hào - Xuyên Thiên Kim Thật Giả Và Tìm Chân Tướng")
        self.assertEqual(du, ngan + " | Hải Cẩu VietSub")
        self.assertNotIn(":", ngan)

    def test_go_ten_kenh_gemini_tu_chen(self):
        for t in ("Tiền tiêu không hết | Hải Cẩu VietSub", "Hải Cẩu VietSub - Tiền tiêu không hết",
                  "Tiền tiêu không hết (Hải Cẩu VietSub)", "\"Tiền tiêu không hết\""):
            self.assertEqual(sv.chuan_tieu_de(t, self.K)[0], "Tiền Tiêu Không Hết", t)

    def test_khong_ten_kenh_thi_chi_ap_luat(self):
        self.assertEqual(sv.chuan_tieu_de("a: b", ""), ("A - B", "A - B"))

    def test_parse_co_kenh_chen_hashtag_va_tu_khoa(self):
        d = sv._parse(TRA_LOI, self.K)
        self.assertEqual(d["title_ngan"], "Trói Nhầm Lương Duyên Tập Ngoại Truyện - Cặp Song Sinh Ra Mắt")
        self.assertEqual(d["title"], d["title_ngan"] + " | Hải Cẩu VietSub")
        self.assertEqual(d["hashtags"][-1], "#HaiCauVietSub")
        self.assertIn("#HaiCauVietSub", d["desc"])
        self.assertEqual(d["tags"][1], "Hải Cẩu VietSub")
        self.assertEqual(d["tags"][0], "trói nhầm lương duyên")
        # Gemini đã tự ghi → không chèn đôi.
        t = TRA_LOI.replace("#ReviewPhim", "#ReviewPhim #haicauvietsub").replace(
            "review phim hay", "review phim hay, hải cẩu vietsub")
        d2 = sv._parse(t, self.K)
        self.assertEqual(sum(h.lower() == "#haicauvietsub" for h in d2["hashtags"]), 1)
        self.assertEqual(sum(x.lower() == "hải cẩu vietsub" for x in d2["tags"]), 1)


class TenGocTests(unittest.TestCase):
    def test_tra_ten_goc_tu_lich_su_nguon(self):
        self.assertEqual(sv.ten_goc("P1-P-1/P1-P-1_x0.8", SETTINGS), GOC)
        # Thư mục có 【】 → bỏ ngoặc; file Bilibili tải về → tên file là tên gốc, bỏ đuôi _哔哩哔哩_bilibili.
        self.assertEqual(sv.ten_goc("P1-1/P1-1_x0.7", SETTINGS),
                         "1-2季 我能复制词条！穿越修仙世界觉醒词条复制系统 — (file: P1-1)")
        self.assertEqual(sv.ten_goc("_错绑良配第一季250w收藏番外 龙凤胎朝朝暮暮登场啦._哔哩哔哩_bilibili_x0.7", SETTINGS),
                         "错绑良配第一季250w收藏番外 龙凤胎朝朝暮暮登场啦.")
        # Nguồn chờ (cho_chinh) cũng tra được; không có chữ Hán ở đâu → "".
        self.assertEqual(sv.ten_goc("EP03/EP03_x0.8", SETTINGS), "后土 — (file: EP03)")
        self.assertEqual(sv.ten_goc("khong_ten_trung/khong_ten_trung_x0.8", SETTINGS), "")
        self.assertEqual(sv.ten_goc("la/la_x0.8", SETTINGS), "")
        self.assertEqual(sv.nguon_cua("P1-P-1/P1-P-1_x0.8", SETTINGS), SETTINGS["src_history"][0])

    def test_tags_gioihan_450(self):
        self.assertEqual(sv.tags_gioihan(["a", " b ", "", "c"]), "a, b, c")
        nhieu = [f"từ khoá số {i:03d}" for i in range(100)]
        ra = sv.tags_gioihan(nhieu)
        self.assertLessEqual(len(ra), 450)
        self.assertTrue(ra.startswith("từ khoá số 000, từ khoá số 001"))
        self.assertEqual(ra, web._tags_gioihan(nhieu))          # server dùng cùng luật


class BocKetQuaTests(unittest.TestCase):
    def test_bon_muc_dung_thu_tu(self):
        d = sv._parse(TRA_LOI)
        # 05/12/2026: không dấu ':' trong tiêu đề → thay ' - '; không tên kênh → title = title_ngan.
        self.assertEqual(d["title"], "Trói Nhầm Lương Duyên Tập Ngoại Truyện - Cặp Song Sinh Ra Mắt")
        self.assertEqual(d["title_ngan"], d["title"])
        self.assertEqual(d["hashtags"], ["#TroiNhamLuongDuyen", "#PhimTrungQuoc", "#NgoaiTruyen",
                                         "#SongSinh", "#ReviewPhim"])
        self.assertEqual(d["tags"][0], "trói nhầm lương duyên")
        self.assertEqual(len(d["tags"]), 5)
        self.assertNotIn("goc_vi", d)
        # Mô tả KHÔNG lẫn dòng HASHTAG/THẺ TAG, nhưng được nối hashtag vào cuối để
        # đăng YouTube/Facebook (chỉ đọc desc) có sẵn hashtag.
        self.assertNotIn("HASHTAG", d["desc"])
        self.assertNotIn("THẺ TAG", d["desc"])
        self.assertTrue(d["desc"].endswith("#TroiNhamLuongDuyen #PhimTrungQuoc #NgoaiTruyen #SongSinh #ReviewPhim"))
        self.assertTrue(d["desc"].startswith("Ngoại truyện"))

    def test_ten_goc_dich_nam_muc(self):
        d = sv._parse("TÊN GỐC DỊCH: Xưởng Đen Vùng Đất Hoang: Bắt Đầu Từ Chế Tạo Đạn Cấp 1\n" + TRA_LOI)
        self.assertEqual(d["goc_vi"], "Xưởng Đen Vùng Đất Hoang: Bắt Đầu Từ Chế Tạo Đạn Cấp 1")
        self.assertEqual(d["title"], "Trói Nhầm Lương Duyên Tập Ngoại Truyện - Cặp Song Sinh Ra Mắt")
        # TÊN GỐC DỊCH đứng cuối cũng không lọt vào mô tả / thẻ tag.
        d2 = sv._parse(TRA_LOI + "TÊN GỐC DỊCH: «Bản dịch cuối»\n")
        self.assertEqual(d2["goc_vi"], "Bản dịch cuối")
        self.assertNotIn("TÊN GỐC", d2["desc"])
        self.assertEqual(d2["tags"][-1], "review phim hay")

    def test_hashtag_dung_sau_the_tag_va_markdown(self):
        t = ("## TIÊU ĐỀ: **Tiêu đề thử nghiệm đủ dài cho bộ kiểm tra**\n"
             "**MÔ TẢ:**\nDòng một của mô tả đủ dài để qua ngưỡng ba mươi ký tự.\nDòng hai.\n"
             "### THẺ TAG: a, b, c\n"
             "HASHTAG: #mot #hai #hai #ba\n")
        d = sv._parse(t)
        self.assertEqual(d["title"], "Tiêu Đề Thử Nghiệm Đủ Dài Cho Bộ Kiểm Tra")   # Viết Hoa Chữ Cái Đầu
        self.assertEqual(d["tags"], ["a", "b", "c"])              # không nuốt dòng HASHTAG
        self.assertEqual(d["hashtags"], ["#mot", "#hai", "#ba"])  # bỏ trùng
        self.assertTrue(d["desc"].endswith("#mot #hai #ba"))

    def test_khong_co_muc_hashtag_thi_lay_trong_mo_ta(self):
        t = ("TIÊU ĐỀ: Một tiêu đề kiểu cũ của bản trả lời trước\n"
             "MÔ TẢ:\nMô tả kiểu cũ, dòng cuối là hashtag như đề bài cũ yêu cầu.\n"
             "#phim #hay\n"
             "THẺ TAG: phim, hay\n")
        d = sv._parse(t)
        self.assertEqual(d["hashtags"], ["#phim", "#hay"])
        self.assertEqual(d["desc"].count("#phim"), 1)             # đã có trong desc → không nối thêm

    def test_ten_muc_trong_ruot_mo_ta_khong_phai_moc(self):
        t = ("TIÊU ĐỀ: Tiêu đề thử nghiệm đủ dài cho bộ kiểm tra này\n"
             "MÔ TẢ:\nTiêu đề: video này nói về hashtag và mô tả: ba từ khoá đứng giữa dòng.\n"
             "Dòng hai của mô tả.\n"
             "HASHTAG: #a #b\nTHẺ TAG: x, y\n")
        d = sv._parse(t)
        self.assertEqual(d["title"], "Tiêu Đề Thử Nghiệm Đủ Dài Cho Bộ Kiểm Tra Này")
        self.assertTrue(d["desc"].startswith("Tiêu đề: video này nói về hashtag"))
        self.assertEqual(d["hashtags"], ["#a", "#b"])

    def test_thieu_muc_bat_buoc_thi_none(self):
        self.assertIsNone(sv._parse("TIÊU ĐỀ: abc\nMÔ TẢ:\nkhông có thẻ tag ở đây cả, dài dài dài\n"))
        self.assertIsNone(sv._parse(""))


class SrtNguonTests(unittest.TestCase):
    def test_gop_tung_doan_khi_thieu_ca_bai(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            (out / "P").mkdir()
            goc = out / "P" / "P_x0.8"
            goc.with_name("P_x0.8_doan.json").write_text(json.dumps(
                {"doan": [{"ten": "P_d01_x0.8"}, {"ten": "P_d02_x0.8"}]}), encoding="utf-8")
            for i in (1, 2):
                (out / "P" / f"P_d0{i}_x0.8_vi.srt").write_text(
                    f"1\n00:00:00,000 --> 00:00:01,000\nĐoạn {i}\n", encoding="utf-8")
            with patch.object(sv, "OUTPUT_DIR", out):
                srts = sv.srt_nguon("P/P_x0.8")
                self.assertEqual([p.name for p in srts], ["P_d01_x0.8_vi.srt", "P_d02_x0.8_vi.srt"])
                self.assertEqual(sv._noi_dung(srts), "Đoạn 1 Đoạn 2")
                goc.with_name("P_x0.8_vi.srt").write_text(
                    "1\n00:00:00,000 --> 00:00:01,000\nCả bài\n", encoding="utf-8")
                self.assertEqual([p.name for p in sv.srt_nguon("P/P_x0.8")], ["P_x0.8_vi.srt"])
                self.assertEqual(sv.srt_nguon("P/khong_co"), [])


def _viec(title, steps, idx=0):
    return {"title": title, "steps": steps, "step_index": idx}


SEO_JSON = {"title": "Tiêu đề A", "desc": "Mô tả dài.", "tags": ["x", "y"], "hashtags": ["#a", "#b"],
            "goc": GOC, "goc_vi": "Xưởng đen vùng đất hoang", "made_at": "2026-12-04T17:20:26"}


class CotSeoTests(unittest.TestCase):
    def test_dang_seo_theo_hang_doi(self):
        b = "P/P_x0.8"
        self.assertEqual(web._dang_seo(b, {"current": None, "pending": []}), "")
        self.assertEqual(web._dang_seo(b, {"current": _viec("P/P_x0.8 — 📑 SEO", ["📑 Sinh SEO (Gemini)"])}), "chay")
        chuoi = _viec("P_x0.8 — ⏩", ["② Dịch", "📑 Sinh SEO (Gemini)", "③ Giọng"], idx=0)
        self.assertEqual(web._dang_seo(b, {"current": chuoi}), "cho")
        chuoi["step_index"] = 1
        self.assertEqual(web._dang_seo(b, {"current": chuoi}), "chay")
        self.assertEqual(web._dang_seo(b, {"current": None,
                                           "pending": [_viec("P/P_x0.8 — 📑 SEO", ["📑 Sinh SEO (Gemini)"])]}), "cho")
        # Việc của video KHÁC, hay việc không có bước SEO → không tính.
        self.assertEqual(web._dang_seo(b, {"current": _viec("Q/Q_x0.8 — 📑 SEO", ["📑 Sinh SEO (Gemini)"])}), "")
        self.assertEqual(web._dang_seo(b, {"current": _viec("P/P_x0.8 — ④", ["④ Dựng"])}), "")

    def test_popup_ctx_doc_file(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            (out / "P").mkdir()
            (out / "P" / "P_x0.8_seo.json").write_text(json.dumps(SEO_JSON, ensure_ascii=False), encoding="utf-8")
            with patch.object(web, "OUTPUT_DIR", out):
                c = web._seo_popup_ctx("P/P_x0.8")
                thieu = web._seo_popup_ctx("P/khong")
        self.assertEqual(c["loi"], "")
        self.assertEqual(c["title"], "Tiêu đề A")
        self.assertEqual(c["desc"], "Mô tả dài.\n\n#a #b")       # hashtag thiếu trong desc → nối vào
        self.assertEqual(c["tags"], "x, y")
        self.assertEqual((c["tags_len"], c["tag_max"]), (4, 450))
        self.assertEqual((c["goc"], c["goc_vi"]), (GOC, "Xưởng đen vùng đất hoang"))
        self.assertEqual(c["made_at"], "2026-12-04 17:20")
        self.assertIn("chưa có bộ SEO", thieu["loi"])

    def test_popup_ba_o_co_nut_copy(self):
        html = web.templates.get_template("_seo.html").render(
            base="P/P_x0.8", ten="P_x0.8", loi="", title="Tiêu đề A", desc="Mô tả.\n\n#a #b",
            tags="x, y", tags_len=4, tag_max=450, goc=GOC, goc_vi="Xưởng đen", made_at="2026-12-04 17:20")
        self.assertEqual(html.count("📋 Copy"), 3)
        self.assertEqual(html.count("<textarea"), 3)
        for o in ("Tiêu đề", "Mô tả kèm hashtag", "Từ khoá (thẻ tag)"):
            self.assertIn(f"<span>{o}</span>", html)
        self.assertIn('data-copy="Tiêu đề A"', html)
        self.assertIn('data-copy="Mô tả.\n\n#a #b"', html)
        self.assertIn('data-copy="x, y"', html)
        self.assertIn("4/450 ký tự", html)
        self.assertIn(GOC, html)
        self.assertIn("Xưởng đen", html)
        self.assertIn(">↻ Viết lại</button>", html)
        self.assertIn('"force": "1"', html)
        self.assertIn('class="modal"', html)
        # Chưa có SEO → chỉ lời báo, không ô nào.
        html2 = web.templates.get_template("_seo.html").render(base="P/P_x0.8", ten="P_x0.8", loi="chưa có")
        self.assertNotIn("<textarea", html2)
        self.assertIn("chưa có", html2)

    def _hang(self, **k):
        r = {"base": "P/P_x0.8", "id": "base:P/P_x0.8", "video": True, "srt": True, "vi": True,
             "audio": True, "sub": True, "tl": False, "seo": False, "thumb": False, "yt": False,
             "fb": False, "doan": 0, "chi_doan": False, "soat": None, "thu60": False,
             "dung": "", "seo_dung": "", "seo_tt": "",
             "sub_path": r"D:\out\P\P_x0.8_sub.mp4", "ten_goc": "P", "co_thu": False,
             "thu_xong": False, "tt": {"kind": ""}}
        r.update(k)
        return r

    def _ve(self, r):
        return web.templates.get_template("_bang.html").render(
            rows=[r], cho=[], chi_thu=[], hd={"paused": False, "ban": False},
            files=[], output_dir="D:/out")

    def test_bang_nut_viet_seo_khi_co_buoc_2(self):
        html = self._ve(self._hang())
        self.assertIn(">📑 Viết SEO</button>", html)
        self.assertIn('hx-post="/seo"', html)
        self.assertNotIn(">📑 Xem SEO</button>", html)
        # Cột ④: ba nút mini + đường dẫn video để copy.
        for nut in ("▶ Xem", "🔁 Render", "📋 Link"):
            self.assertIn(nut, html)
        self.assertNotIn("▶ Xem video</button>", html)        # nhãn dài cũ đã bỏ
        self.assertIn('data-copy="D:\\out\\P\\P_x0.8_sub.mp4"', html)
        self.assertIn('class="mini xemvideo"', html)
        self.assertIn('class="mini renderlai"', html)

    def test_bang_tick_xanh_va_xem_seo_khi_da_co(self):
        html = self._ve(self._hang(seo=True, seo_tt="Tiêu đề A"))
        self.assertIn('class="okc oseo"', html)
        self.assertIn(">📑 Xem SEO</button>", html)
        self.assertIn('hx-get="/partials/seo?base=P/P_x0.8"', html)
        self.assertIn('hx-target="#socau"', html)
        self.assertNotIn(">📑 Viết SEO</button>", html)
        self.assertNotIn(">↻ Viết lại</button>", html)           # ↻ nằm trong popup

    def test_bang_dang_viet_va_chua_co_buoc_2(self):
        self.assertIn("⏳ đang viết", self._ve(self._hang(seo_dung="chay")))
        self.assertIn("⏳ đã xếp", self._ve(self._hang(seo_dung="cho")))
        html = self._ve(self._hang(vi=False))
        self.assertIn("cần ②", html)
        self.assertNotIn(">📑 Viết SEO</button>", html)


if __name__ == "__main__":
    unittest.main()
