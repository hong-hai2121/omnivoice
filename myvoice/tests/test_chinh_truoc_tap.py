# -*- coding: utf-8 -*-
"""🎛 Chỉnh trước video nguồn theo tập (08/12/2026 — user: "sau khi tải có thể ấn xem trước mỗi
video và chèn icon che đi vào video gốc, các icon giống bên myvideo; chỉnh phóng to và lật").
Kiểm: sổ chinh_truoc.json (scripts/video_chinhtruoc.py), chuỗi filter ffmpeg của video_khung,
và các route web (khung, phát file, lưu, bỏ). Không chạy ffmpeg, không mở app nào."""
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
for _p in (str(REPO), str(REPO / "myvoice" / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import video_chinhtruoc as vct  # noqa: E402
import video_khung  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

with patch("threading.Thread.start"):
    from myvoice.web import core, server  # noqa: E402


class SoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="chinhtruoc_"))
        self._p = patch.object(vct, "FILE", self.tmp / "chinh_truoc.json")
        self._p.start()
        self.png = self.tmp / "live_ngang.png"
        self.png.write_bytes(b"\x89PNG\r\n\x1a\n")
        self._h = patch.object(vct, "HINHDAN_DIR", self.tmp)
        self._h.start()

    def tearDown(self):
        self._p.stop()
        self._h.stop()

    def test_luu_doc_bo(self):
        self.assertEqual(vct.doc("95"), {})
        r = vct.luu("95", zoom=130, lat=True,
                    hinhdan={"mau": "live_ngang.png", "x": 1400.0, "y": "40", "w": 480}, src="C:/x/BV1.mp4")
        self.assertEqual(r["zoom"], 130)
        self.assertTrue(r["lat"])
        self.assertEqual(r["hinhdan"], {"mau": "live_ngang.png", "x": 1400, "y": 40, "w": 480})
        self.assertEqual(r["src"], "BV1.mp4")
        self.assertEqual(vct.doc(95)["zoom"], 130)          # khoá chuẩn "95"
        self.assertIn("95", vct.tat_ca())
        self.assertTrue(vct.bo("95"))
        self.assertEqual(vct.doc("95"), {})
        self.assertFalse(vct.bo("95"))

    def test_zoom_kep_va_hinhdan_tat(self):
        r = vct.luu("7", zoom=999, lat=None, hinhdan=None, hinhdan_tat=True)
        self.assertEqual(r["zoom"], 200)
        self.assertNotIn("lat", r)
        self.assertEqual(r["hinhdan"], {"tat": True})
        # Không còn gì riêng → bản ghi bị xoá hẳn.
        self.assertEqual(vct.luu("7", zoom="x", lat=None, hinhdan={"mau": "../a.png", "x": 0, "y": 0, "w": 50}), {})
        self.assertEqual(vct.doc("07"), {})

    def test_ap_dung_uu_tien_rieng(self):
        self.assertEqual(vct.ap_dung("1", 120, False), (120, False, None))
        vct.luu("1", zoom=150, lat=True, hinhdan={"mau": "live_ngang.png", "x": 10, "y": 20, "w": 300})
        zoom, lat, hd = vct.ap_dung("01", 120, False)
        self.assertEqual((zoom, lat), (150, True))
        self.assertEqual(hd, (self.png, 10, 20, 300))
        # Mẫu mất file → không dán nhưng phóng/lật vẫn theo bản riêng.
        self.png.unlink()
        self.assertEqual(vct.ap_dung("1", 120, False)[2], None)
        # Chỉ ghi lật riêng → phóng vẫn theo chung.
        vct.luu("2", lat=False)
        self.assertEqual(vct.ap_dung("2", 125, True), (125, False, None))

    def test_mac_dinh_uu_tien_sau_rieng_truoc_chung(self):
        """📌 mặc định (09/12/2026): riêng tập > mặc định > ô chung; hình dán mặc định dời theo cỡ video."""
        self.assertEqual(vct.doc_mac_dinh(), {})
        md = vct.luu_mac_dinh(zoom=150, lat=True, hinhdan={"mau": "live_ngang.png", "x": 1400, "y": 40, "w": 480},
                              kich_thuoc=(1920, 1080))
        self.assertEqual((md["zoom"], md["lat"], md["hinhdan"]["kw"], md["hinhdan"]["kh"]), (150, True, 1920, 1080))
        self.assertNotIn("_mac_dinh", vct.tat_ca())            # bảng tập không coi là "tập"
        # Tập chưa chỉnh riêng → theo mặc định; video 1440×1080 → hình dán dời theo tỷ lệ ngang.
        hl = vct.hieu_luc("3", 120, False, (1440, 1080))
        self.assertEqual((hl["zoom"], hl["lat"], hl["tu"]), (150, True, {"zoom": "mặc định", "lat": "mặc định", "che": "chung", "cat_dau": "chung", "hinhdan": "mặc định"}))
        self.assertEqual(hl["hinhdan"], {"mau": "live_ngang.png", "x": 1050, "y": 40, "w": 360})
        self.assertEqual(vct.ap_dung("3", 120, False, kich_thuoc=(1440, 1080)), (150, True, (self.png, 1050, 40, 360)))
        self.assertEqual(vct.ap_dung("3", 120, False)[2], (self.png, 1400, 40, 480))   # không biết cỡ → giữ nguyên
        # Riêng tập đè mặc định; "không dán" riêng thắng hình dán mặc định.
        vct.luu("3", zoom=110, hinhdan_tat=True)
        hl = vct.hieu_luc("3", 120, False, (1920, 1080))
        self.assertEqual((hl["zoom"], hl["lat"], hl["hinhdan"]), (110, True, None))
        self.assertEqual(hl["tu"], {"zoom": "riêng", "lat": "mặc định", "che": "chung", "cat_dau": "chung", "hinhdan": "riêng"})
        # Mặc định "không dán" + không lật → tập khác theo đó, zoom về ô chung khi mặc định không ghi zoom.
        vct.luu_mac_dinh(lat=False, hinhdan_tat=True)
        self.assertEqual(vct.ap_dung("4", 125, True), (125, False, None))

    def test_ba_bo_mac_dinh_doc_vuong_ngang(self):
        """12/12/2026: 📌 mặc định tách theo hình dáng video nguồn, không lẫn sang nhau."""
        for wh, loai in (((1080, 1920), "doc"), ((1080, 1440), "doc"), ((1080, 1080), "vuong"),
                         ((1440, 1080), "ngang"), ((1920, 1080), "ngang"), (None, "ngang"), ((0, 0), "ngang")):
            self.assertEqual(vct.loai_khung(wh), loai, wh)
        # Chỉ có bộ ngang: vuông theo ngang; dọc KHÔNG theo (115 %, không lật, không dán).
        vct.luu_mac_dinh(zoom=130, lat=True, hinhdan={"mau": "live_ngang.png", "x": 1000, "y": 30, "w": 400},
                         kich_thuoc=(1440, 1080), cat_dau=8)
        self.assertEqual(vct.ap_dung("5", 120, True, kich_thuoc=(1920, 1080))[:2], (130, True))
        self.assertEqual(vct.ap_dung("5", 120, False, kich_thuoc=(1080, 1080))[:2], (130, True))
        self.assertEqual(vct.ap_dung("5", 120, True, kich_thuoc=(1080, 1920)), (115, False, None))
        self.assertEqual(vct.cat_dau_hieu_luc("5", (1080, 1920)), 5.0)
        # Lưu bộ dọc và bộ vuông → mỗi dạng một số, bộ ngang giữ nguyên.
        vct.luu_mac_dinh(zoom=110, lat=True, kich_thuoc=(1080, 1920), cat_dau=2)
        vct.luu_mac_dinh(zoom=105, lat=False, kich_thuoc=(1080, 1080))
        self.assertEqual([vct.ap_dung("5", 120, False, kich_thuoc=wh)[:2]
                          for wh in ((1080, 1920), (1080, 1080), (1920, 1080))],
                         [(110, True), (105, False), (130, True)])
        self.assertEqual(vct.cat_dau_hieu_luc("5", (1080, 1920)), 2.0)
        self.assertEqual({k: v["zoom"] for k, v in vct.bo_mac_dinh().items()}, {"doc": 110, "vuong": 105, "ngang": 130})
        self.assertEqual(vct.tat_ca(), {})                     # không lẫn vào danh sách tập
        # Riêng tập vẫn thắng.
        vct.luu("5", zoom=150)
        self.assertEqual(vct.ap_dung("5", 120, False, kich_thuoc=(1080, 1920))[:2], (150, True))

    def test_ap_dung_cho_tap_theo_ten_thu_muc(self):
        vct.luu("95", zoom=140)
        self.assertEqual(vct.ap_dung_cho_tap(Path("D:/x/G95 - Truyện"), 120, False)[0], 140)
        self.assertEqual(vct.ap_dung_cho_tap(Path("D:/x/output"), 120, False), (120, False, None))


class LocNguonTests(unittest.TestCase):
    def test_khong_hinh_dan(self):
        self.assertEqual(video_khung.loc_nguon(False, 1.0), "[0:v]setpts=PTS*1.000000,fps=30[nguon];")
        self.assertTrue(video_khung.loc_nguon(True, 0.5).startswith("[0:v]hflip,setpts=PTS*0.500000"))

    def test_hinh_dan_sau_lat_truoc_setpts(self):
        s = video_khung.loc_nguon(True, 1.2, (Path("a.png"), 100, 20, 481), 3)
        self.assertIn("[0:v]hflip,null[ng0];", s)
        self.assertIn("[3:v]scale=481:-1:flags=lanczos[hd];", s)
        self.assertIn("[ng0][hd]overlay=100:20:format=auto[ng1];", s)
        self.assertTrue(s.endswith("[ng1]setpts=PTS*1.200000,fps=30[nguon];"))
        # Thiếu chỉ số input → không dán.
        self.assertNotIn("overlay", video_khung.loc_nguon(False, 1.0, (Path("a.png"), 0, 0, 100), None))

    def test_nen_mo_cho_nguon_hep(self):
        """09/12/2026: video nguồn hẹp hơn 16:9 → nền mờ hai bên, giữa giữ trọn chiều cao (không cắt mép)."""
        self.assertTrue(video_khung.nguon_hep(1440, 1080))
        self.assertTrue(video_khung.nguon_hep(1080, 1920))
        self.assertFalse(video_khung.nguon_hep(1920, 1080))
        self.assertFalse(video_khung.nguon_hep(0, 1080))
        f, z, thanh = video_khung.loc_nen_mo(1920, 1080, 1.0)
        self.assertEqual((z, thanh), (1.0, 0))
        self.assertTrue(f.startswith("split[nm1][nm2];[nm1]scale=320:180:force_original_aspect_ratio=increase"))
        # 17/12/2026: mờ ở khung nhỏ rồi phóng lên — gblur cỡ 1920×1080 làm dựng chậm ~5 lần
        self.assertIn("gblur=sigma=4,", f)
        self.assertIn(",scale=1920:1080:flags=bilinear[nen]", f)
        self.assertIn("gblur=sigma=", f)
        self.assertIn("[nm2]scale=-2:1080:flags=lanczos,crop=min(iw\\,1920):min(ih\\,1080)[giua]", f)
        self.assertTrue(f.endswith("[nen][giua]overlay=(W-w)/2:(H-h)/2:shortest=0"))
        self.assertNotIn("unsharp", f)
        f2, z2, _ = video_khung.loc_nen_mo(1920, 1080, 1.2, che=True)
        self.assertEqual(z2, 1.2)
        self.assertIn("[nm2]crop=iw:ih*0.7900:0:ih*0.08,scale=-2:1296:flags=lanczos,unsharp", f2)

    def test_bia_hai_ben_chi_cho_video_doc(self):
        """12/12/2026: chỉ video DỌC chuẩn giữ trọn ở giữa + bìa; 4:3, 1:1, 16:9 giữ như cũ."""
        self.assertTrue(video_khung.nguon_doc(1080, 1920))
        self.assertTrue(video_khung.nguon_doc(1080, 1440))
        for w, h in ((1080, 1080), (1440, 1080), (1920, 1080), (0, 1080)):
            self.assertFalse(video_khung.nguon_doc(w, h))
        # 9:16: trọn chiều cao trong ô 608; phóng 120 % thì cắt giữa theo ô.
        f, z, thanh = video_khung.loc_bia_doc(1920, 1080, 1080, 1920, 1.0, 608)
        self.assertAlmostEqual(z, 1.0, places=2)
        self.assertEqual(thanh, 0)
        self.assertEqual(f, "scale=608:1080:flags=lanczos,crop=608:1080,pad=1920:1080:(ow-iw)/2:0:black")
        self.assertTrue(video_khung.loc_bia_doc(1920, 1080, 1080, 1920, 1.2, 608)[0].startswith("scale=728:1296:"))
        self.assertIn("unsharp", video_khung.loc_bia_doc(1920, 1080, 480, 854, 1.0, 608)[0])
        # Ô nở theo mức phóng (12/12/2026): 100/110/115/120 % → 608/668/698/730; trần BIA_DOC_O_MAX.
        self.assertEqual([video_khung.o_bia_doc(1080, 1920, z) for z in (1.0, 1.1, 1.15, 1.2, 2.0)],
                         [608, 668, 698, 730, 864])
        self.assertEqual([video_khung.o_bia_doc(w, h) for w, h in ((1080, 1440), (1080, 2400))], [810, 486])
        f, z, _ = video_khung.loc_bia_doc(1920, 1080, 1080, 1920, 1.15, 698)
        self.assertTrue(f.startswith("scale=698:1242:") and ",crop=698:1080," in f, f)

    def test_bia_moi_nguon_hep(self):
        """16/12/2026: nguồn vuông / 4:3 cũng có bìa — ô video rộng đúng bằng hình đã phóng."""
        o = video_khung.o_bia_doc
        self.assertEqual([o(1440, 1080), o(1080, 1080), o(1440, 1080, 1.2), o(1440, 1080, 1.5)],
                         [1440, 1080, 1728, 1920])
        self.assertEqual(o(1440, 1080, che=True), 1822)          # bỏ mép trên/dưới → hình rộng thêm
        self.assertEqual(o(1080, 1920, che=True), 608)           # nguồn dọc: ô không đổi
        f, _, _ = video_khung.loc_bia_doc(1920, 1080, 1440, 1080, 1.0, 1440, lot_mo=True)
        self.assertTrue(f.startswith("split[nm1][nm2];") and "gblur" in f and f.count("pad=") == 0, f)

    def test_ve_bia_vua_o(self):
        import video_bia
        for kieu in video_bia.KIEU:
            for o in (608, 698, 1080, 1440, 1728):
                bia = video_bia.ve_ngang(kieu, o)
                self.assertEqual(bia.size, (1920, 1080))
                trai, phai = (1920 - o) // 2, (1920 + o) // 2
                self.assertEqual([bia.getpixel((x, 540))[3] for x in (trai - 1, trai, 960, phai - 1, phai)],
                                 [255, 0, 0, 0, 255], (kieu, o))
                # Kiểu có nền riêng phải đặc kín hai bên; kiểu nền mờ để hở cho video mờ lót dưới.
                goc = bia.getpixel((2, 2))[3]
                self.assertEqual(goc, 0 if video_bia.lot_video_mo(kieu) else 255)
        self.assertIsNone(video_bia.ve_ngang(1, 1900))

    def test_kieu_bia_theo_tap(self):
        """Cùng tập luôn cùng kiểu; 4 tập liền nhau đủ 4 kiểu đang bật; hai tập kề nhau không
        trùng; kiểu 5 nền mờ tạm tắt (17/12/2026)."""
        import video_bia
        k = video_bia.kieu_cua_tap
        day = [k(i) for i in range(0, 500)]
        self.assertEqual(day, [k(f"K{i} - truyện") for i in range(0, 500)])
        self.assertTrue(all(len(set(day[i:i + 4])) == 4 for i in range(0, 500, 4)))
        self.assertFalse(any(a == b for a, b in zip(day, day[1:])))
        self.assertEqual(set(day), {1, 2, 3, 4})
        self.assertIn(k("output"), video_bia.kieu_bat())

    def test_chuan_sticker(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.png"
            p.write_bytes(b"png")
            self.assertEqual(video_khung.chuan_sticker((str(p), "10.0", -5, 481)), (p, 10, 0, 480))
            self.assertIsNone(video_khung.chuan_sticker((p, 0, 0, 4)))
            self.assertIsNone(video_khung.chuan_sticker((Path(d) / "thieu.png", 0, 0, 100)))
            self.assertIsNone(video_khung.chuan_sticker(None))


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ctweb_"))
        self.video = self.tmp / "BV1abc.mp4"
        self.video.write_bytes(b"\x00" * 64)
        self.png = self.tmp / "live_ngang.png"
        self.png.write_bytes(b"\x89PNG\r\n\x1a\n")
        self.patches = [
            patch.object(vct, "FILE", self.tmp / "chinh_truoc.json"),
            patch.object(vct, "HINHDAN_DIR", self.tmp),
            patch.object(core, "nguon_video_cua_so_tap",
                         lambda ep: (self.video, "") if vct.chuan_ep(ep) == "95" else (None, "chưa tải")),
            patch.object(server, "_ct_kich_thuoc", lambda p: (1920, 1080)),
            patch.object(core, "load_options", lambda: {"ngang_nguon_zoom": 120, "ngang_nguon_lat": False,
                                                        "ngang_tu_nguon": False}),
            patch.object(core, "save_options", lambda d: self.saved.update(d)),
            patch.object(vct, "mau_hinhdan", lambda: [{"ten": "live_ngang.png", "path": self.png,
                                                        "w": 960, "h": 240, "doc": False}]),
        ]
        self.saved = {}
        for p in self.patches:
            p.start()
        self.c = TestClient(server.app)
        self.c.cookies.set(server.COOKIE, server.TOKEN)

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_khung_mo_duoc(self):
        r = self.c.get("/partials/chinhtruoc?ep=95")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Chỉnh trước tập 95", r.text)
        self.assertIn("/chinhtruoc/nguon?ep=95", r.text)
        self.assertIn("live_ngang.png", r.text)
        self.assertIn("ctBatTuNguon", r.text)           # 🎞 đang tắt → cảnh báo + ô bật
        r = self.c.get("/partials/chinhtruoc?ep=96")
        self.assertIn("Không mở được khung: chưa tải", r.text)

    def test_phat_file_nguon(self):
        self.assertEqual(self.c.get("/chinhtruoc/nguon?ep=95").status_code, 200)
        self.assertEqual(self.c.get("/chinhtruoc/nguon?ep=96").status_code, 404)
        self.assertEqual(self.c.get("/hinhdan/tep?f=live_ngang.png").status_code, 200)
        self.assertEqual(self.c.get("/hinhdan/tep?f=../x.png").status_code, 404)

    def test_luu_va_bo(self):
        r = self.c.post("/chinhtruoc/luu", data={"ep": "95", "zoom": "135", "lat": "1", "hd_mau": "live_ngang.png",
                                                 "hd_x": "1400", "hd_y": "40", "hd_w": "480", "bat_tu_nguon": "1"})
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertEqual(d["rieng"]["zoom"], 135)
        self.assertTrue(d["rieng"]["lat"])
        self.assertEqual(d["rieng"]["hinhdan"]["x"], 1400)
        self.assertEqual(d["rieng"]["src"], "BV1abc.mp4")
        self.assertTrue(d["da_bat_tu_nguon"])
        self.assertEqual(self.saved, {"ngang_tu_nguon": True})
        self.assertEqual(vct.ap_dung("95", 120, False), (135, True, (self.png, 1400, 40, 480)))
        # Mẫu không có → 400, bản ghi cũ giữ nguyên.
        r = self.c.post("/chinhtruoc/luu", data={"ep": "95", "zoom": "100", "hd_mau": "khongco.png"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(vct.doc("95")["zoom"], 135)
        # "khong" = không dán riêng tập này.
        r = self.c.post("/chinhtruoc/luu", data={"ep": "95", "zoom": "120", "lat": "0", "hd_mau": "khong"})
        self.assertEqual(r.json()["rieng"]["hinhdan"], {"tat": True})
        r = self.c.post("/chinhtruoc/bo", data={"ep": "95"})
        self.assertTrue(r.json()["co"])
        self.assertEqual(vct.doc("95"), {})

    def test_luu_mac_dinh_va_khung_mo_theo_mac_dinh(self):
        r = self.c.post("/chinhtruoc/macdinh", data={"zoom": "140", "lat": "1", "hd_mau": "live_ngang.png",
                                                     "hd_x": "1400", "hd_y": "40", "hd_w": "480", "kw": "1920", "kh": "1080"})
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertEqual((d["mac_dinh"]["zoom"], d["mac_dinh"]["lat"], d["mac_dinh"]["hinhdan"]["kw"]), (140, True, 1920))
        self.assertEqual(vct.doc("95"), {})                     # không ghi riêng tập nào
        # Khung tập 95 (chưa chỉnh riêng) mở lên là thấy 140% + lật + hình dán, nhãn "mặc định".
        html = self.c.get("/partials/chinhtruoc?ep=95").text
        self.assertIn('id="ctZoomK" min="100" max="200" step="5" value="140"', html)
        self.assertIn('id="ctLat" checked', html)
        self.assertIn("Đang lấy theo <b>mặc định</b>", html)
        self.assertIn('let hd = {"mau": "live_ngang.png"', html)
        self.assertIn("📌 Lưu mặc định video NGANG", html)
        # Khung xem trước = bản ngang 16:9 (video mock 1920×1080 → không nền mờ, giữa 100 %).
        self.assertIn('style="aspect-ratio: 16 / 9;', html)
        self.assertNotIn('id="ctNen"', html)
        self.assertIn('id="ctZoom" style="left: 0.000%; width: 100.000%; top: 0.000%; height: 100.000%"', html)
        self.assertIn('class="ct-vungdoc" style="left: 21.875%; width: 56.250%"', html)
        self.assertNotIn("Về cài đặt chung", html)
        self.assertEqual(self.c.post("/chinhtruoc/macdinh", data={"hd_mau": "khongco.png"}).status_code, 400)


    def test_khung_video_doc(self):
        """Video dọc: khung 🎛 vẽ bìa hai bên, nhãn DỌC, 📌 lưu vào bộ dọc."""
        import video_bia
        with patch.object(server, "_ct_kich_thuoc", lambda p: (1080, 1920)):
            html = self.c.get("/partials/chinhtruoc?ep=95").text
            kieu = video_bia.kieu_cua_tap(95)                  # 115 % → ô 698
            self.assertIn(f'class="ct-bia" id="ctBia" src="/chinhtruoc/bia?kieu={kieu}&o=698', html)
            self.assertEqual('id="ctNen"' in html, video_bia.lot_video_mo(kieu))
            self.assertIn("Video DỌC chuẩn", html)
            self.assertIn("📌 Lưu mặc định video DỌC chuẩn", html)
            self.assertIn('step="5" value="115"', html)        # dọc mặc định 115 %, không theo ô chung 120 %
            d = self.c.post("/chinhtruoc/macdinh", data={"zoom": "110", "lat": "0", "hd_mau": "khong",
                                                         "kw": "1080", "kh": "1920"}).json()
            self.assertEqual(d["loai"], "doc")
            html = self.c.get("/partials/chinhtruoc?ep=95").text
            self.assertIn('step="5" value="110"', html)
            self.assertIn(f'src="/chinhtruoc/bia?kieu={kieu}&o=668', html)
        html = self.c.get("/partials/chinhtruoc?ep=95").text   # video ngang không bị ảnh hưởng
        self.assertIn('step="5" value="120"', html)
        self.assertNotIn('class="ct-bia"', html)
        for o in (608, 1920):                                  # 1920: kín khung, trả ảnh trong suốt
            r = self.c.get(f"/chinhtruoc/bia?kieu=2&o={o}")
            self.assertEqual((r.status_code, r.headers["content-type"]), (200, "image/png"))
        self.assertEqual(self.c.get("/chinhtruoc/bia?kieu=9&o=608").status_code, 404)


class CatDauTests(unittest.TestCase):
    """✂ Bỏ N giây đầu video nguồn (11/12/2026 — user: "cắt số giây đầu video trước khi làm video nền,
    cùng cấp với tắt âm thanh video gốc; đoạn đầu vẫn cần nhận diện giọng nói trước khi cắt; mặc
    định 5s có thể thay đổi sau"): sổ riêng tập > 📌 mặc định > 5 s; route lưu; khung hiện ô."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="catdau_"))
        self.video = self.tmp / "BV1abc.mp4"
        self.video.write_bytes(b"\x00" * 64)
        self.patches = [
            patch.object(vct, "FILE", self.tmp / "chinh_truoc.json"),
            patch.object(vct, "HINHDAN_DIR", self.tmp),
            patch.object(core, "nguon_video_cua_so_tap",
                         lambda ep: (self.video, "") if vct.chuan_ep(ep) == "95" else (None, "chưa tải")),
            patch.object(server, "_ct_kich_thuoc", lambda p: (1920, 1080)),
            patch.object(core, "load_options", lambda: {"ngang_nguon_zoom": 120, "ngang_nguon_lat": False,
                                                        "ngang_tu_nguon": True}),
            patch.object(core, "save_options", lambda d: None),
            patch.object(vct, "mau_hinhdan", lambda: []),
        ]
        for p in self.patches:
            p.start()
        self.c = TestClient(server.app)
        self.c.cookies.set(server.COOKIE, server.TOKEN)

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_doc_cat_dau(self):
        self.assertEqual(vct.doc_cat_dau("5"), 5.0)
        self.assertEqual(vct.doc_cat_dau("2,5"), 2.5)
        self.assertEqual(vct.doc_cat_dau(0), 0.0)
        self.assertEqual(vct.doc_cat_dau("-3"), 0.0)
        self.assertEqual(vct.doc_cat_dau("9999"), 600.0)
        self.assertIsNone(vct.doc_cat_dau(""))
        self.assertIsNone(vct.doc_cat_dau(None))
        self.assertEqual(vct.doc_cat_dau("rác", 5.0), 5.0)

    def test_mac_dinh_5_giay_roi_mac_dinh_luu_roi_rieng(self):
        self.assertEqual(vct.CAT_DAU_MAC_DINH, 5.0)
        hl = vct.hieu_luc("95", 120, False)
        self.assertEqual((hl["cat_dau"], hl["tu"]["cat_dau"]), (5.0, "chung"))
        self.assertEqual(vct.cat_dau_hieu_luc("95"), 5.0)
        # 📌 mặc định 8 s → tập chưa chỉnh riêng theo đó; 0 cũng là một giá trị (không bỏ).
        md = vct.luu_mac_dinh(zoom=120, cat_dau="8")
        self.assertEqual(md["cat_dau"], 8.0)
        hl = vct.hieu_luc("95", 120, False)
        self.assertEqual((hl["cat_dau"], hl["tu"]["cat_dau"]), (8.0, "mặc định"))
        r = vct.luu("95", cat_dau=0)
        self.assertEqual(r["cat_dau"], 0.0)
        hl = vct.hieu_luc("95", 120, False)
        self.assertEqual((hl["cat_dau"], hl["tu"]["cat_dau"]), (0.0, "riêng"))
        # Không gửi cat_dau → không ghi khoá (zoom riêng vẫn lưu được), về theo mặc định.
        self.assertNotIn("cat_dau", vct.luu("95", zoom=130))
        self.assertEqual(vct.cat_dau_hieu_luc("95"), 8.0)
        # ap_dung cũ vẫn trả 3 phần tử như trước (không phá chỗ gọi).
        self.assertEqual(len(vct.ap_dung("95", 120, False)), 3)

    def test_cat_dau_cho_tap_theo_thu_muc(self):
        logs = []
        self.assertEqual(vct.cat_dau_cho_tap(Path("D:/x/G95 - Truyện"), log=logs.append), 5.0)
        self.assertIn("bỏ 5 giây đầu", logs[0])
        vct.luu("95", cat_dau="12.5")
        self.assertEqual(vct.cat_dau_cho_tap(Path("D:/x/G95 - Truyện")), 12.5)
        self.assertEqual(vct.cat_dau_cho_tap(Path("D:/x/output")), 5.0)

    def test_route_luu_va_mac_dinh(self):
        d = self.c.post("/chinhtruoc/luu", data={"ep": "95", "zoom": "120", "lat": "0", "hd_mau": "khong",
                                                 "cat_dau": "7,5"}).json()
        self.assertEqual(d["rieng"]["cat_dau"], 7.5)
        self.assertEqual(vct.cat_dau_hieu_luc("95"), 7.5)
        d = self.c.post("/chinhtruoc/macdinh", data={"zoom": "120", "hd_mau": "khong", "cat_dau": "3"}).json()
        self.assertEqual(d["mac_dinh"]["cat_dau"], 3.0)
        # Trang cũ còn mở không gửi cat_dau → không đụng khoá.
        d = self.c.post("/chinhtruoc/luu", data={"ep": "95", "zoom": "125", "hd_mau": "khong"}).json()
        self.assertNotIn("cat_dau", d["rieng"])
        self.assertEqual(vct.cat_dau_hieu_luc("95"), 3.0)

    def test_khung_co_o_co_chu(self):
        html = self.c.get("/partials/chinhtruoc?ep=95").text
        self.assertIn("✂ Bỏ giây đầu video gốc", html)
        self.assertIn('id="ctCat" min="0" max="600" step="0.5" value="5"', html)
        self.assertIn("⏩ Xem từ mốc cắt", html)
        self.assertIn("chưa có (mặc định 5 giây)", html)
        self.assertIn('fd.append("cat_dau"', html)
        vct.luu_mac_dinh(cat_dau="2.5")
        vct.luu("95", cat_dau="10")
        html = self.c.get("/partials/chinhtruoc?ep=95").text
        self.assertIn('value="10"', html)
        self.assertIn("Đang lấy theo <b>riêng</b>. 📌 Mặc định đã lưu: <b>2.5 giây</b>", html)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "cần ffmpeg + ffprobe")
class CatDauDungThatTests(unittest.TestCase):
    """build_video(source_video=…, source_cat_dau=4) trên video lavfi 10 s: 4 s đầu ĐỎ, sau XANH →
    video nền ra không còn khung đỏ nào (kể cả khi lặp lại vì giọng dài hơn), thời lượng = giọng."""

    def _mau_tai(self, video: Path, t: float) -> str:
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t}", "-i", str(video), "-frames:v", "1",
                            "-vf", "crop=2:2:iw/2:ih/2,format=rgb24", "-f", "rawvideo", "-"],
                           capture_output=True, check=True)
        b = r.stdout[:3]
        return "do" if b[0] > 150 and b[1] < 100 else "xanh" if b[1] > 150 else f"?{tuple(b)}"

    def test_bo_4_giay_dau(self):
        import json
        import video_khung as vk
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            nguon, giong = d / "nguon.mp4", d / "giong.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-y",
                            "-f", "lavfi", "-i", "color=c=red:s=640x360:r=25:d=4",
                            "-f", "lavfi", "-i", "color=c=lime:s=640x360:r=25:d=6",
                            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=24000:d=10",
                            "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-map", "2:a",
                            "-c:v", "libx264", "-preset", "ultrafast", "-g", "50", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", str(nguon)], check=True)
            # Giọng 14 s > 6 s còn lại × KEO_MAX 2 → video phải LẶP: lượt lặp cũng phải từ mốc 4 s.
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                            "-i", "sine=frequency=330:sample_rate=24000", "-t", "14", "-ac", "1", str(giong)], check=True)
            out, goc = d / "YOUTUBE.mp4", d / "YOUTUBE_goc.mp4"
            vk.USE_GPU = False
            logs = []
            vk.build_video(giong, log=logs.append, output=out, goc_out=goc, source_video=nguon,
                           source_zoom=1.0, source_cat_dau=4)
            self.assertTrue(out.exists() and goc.exists())
            self.assertAlmostEqual(vk.get_duration(out), 14.0, delta=0.3)
            for t in (0.2, 3, 6, 11, 13.5):
                self.assertEqual(self._mau_tai(out, t), "xanh", f"khung ở {t}s")
            self.assertEqual(self._mau_tai(goc, 0.2), "xanh")
            self.assertTrue(any("✂ bỏ 4s đầu" in m for m in logs), logs)
            self.assertEqual(json.loads(goc.with_suffix(".json").read_text(encoding="utf-8"))["cat_dau"], 4.0)
            # Không bỏ → khung đầu vẫn đỏ (đối chứng).
            out2 = d / "KHONG.mp4"
            vk.build_video(giong, log=logs.append, output=out2, source_video=nguon, source_zoom=1.0)
            self.assertEqual(self._mau_tai(out2, 0.2), "do")
            # Quãng bỏ dài hơn video → không bỏ, cảnh báo.
            out3 = d / "DAI.mp4"
            logs.clear()
            vk.build_video(giong, log=logs.append, output=out3, source_video=nguon, source_zoom=1.0, source_cat_dau=9.8)
            self.assertEqual(self._mau_tai(out3, 0.2), "do")
            self.assertTrue(any("không bỏ được" in m for m in logs), logs)


class CheChuTests(unittest.TestCase):
    """✂ Che chữ Trung theo tập ở khung 🎛 (12/12/2026 — user: "mang chức năng này vào phần chỉnh
    trước, ấn check / bỏ xem được ở preview") + ô tick nhanh 🎞 phía trên bảng tập."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ctche_"))
        self.video = self.tmp / "BV1abc.mp4"
        self.video.write_bytes(b"\x00" * 64)
        self.opts = {"ngang_nguon_zoom": 120, "ngang_nguon_lat": False, "ngang_tu_nguon": False,
                     "che_chu_trung": False}
        self.patches = [
            patch.object(vct, "FILE", self.tmp / "chinh_truoc.json"),
            patch.object(vct, "HINHDAN_DIR", self.tmp),
            patch.object(core, "nguon_video_cua_so_tap",
                         lambda ep: (self.video, "") if vct.chuan_ep(ep) == "95" else (None, "chưa tải")),
            patch.object(server, "_ct_kich_thuoc", lambda p: (1920, 1080)),
            patch.object(core, "load_options", lambda: dict(self.opts)),
            patch.object(core, "save_options", lambda d: self.opts.update(d)),
            patch.object(vct, "mau_hinhdan", lambda: []),
        ]
        for p in self.patches:
            p.start()
        self.c = TestClient(server.app)
        self.c.cookies.set(server.COOKIE, server.TOKEN)

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_rieng_truoc_mac_dinh_truoc_chung(self):
        self.assertEqual(vct.hieu_luc("95", 120, False)["che"], False)                 # mặc định cũ: không che
        hl = vct.hieu_luc("95", 120, False, che_chung=True)
        self.assertEqual((hl["che"], hl["tu"]["che"]), (True, "chung"))
        vct.luu_mac_dinh(zoom=120, che=False, kich_thuoc=(1920, 1080))
        hl = vct.hieu_luc("95", 120, False, (1920, 1080), che_chung=True)
        self.assertEqual((hl["che"], hl["tu"]["che"]), (False, "mặc định"))
        self.assertEqual(vct.luu("95", zoom=130, che=True)["che"], True)
        hl = vct.hieu_luc("95", 120, False, (1920, 1080), che_chung=False)
        self.assertEqual((hl["che"], hl["tu"]["che"]), (True, "riêng"))
        self.assertNotIn("che", vct.luu("95", zoom=130))                                # không gửi → không ghi
        self.assertNotIn("che", vct.luu_mac_dinh(zoom=120))

    def test_che_cho_tap_theo_thu_muc(self):
        logs = []
        self.assertFalse(vct.che_cho_tap(Path("D:/x/G95 - Truyện"), False, log=logs.append))
        self.assertTrue(vct.che_cho_tap(Path("D:/x/G95 - Truyện"), True, log=logs.append))
        self.assertEqual(logs, [])                                   # theo ô chung thì không ghi dòng nào
        vct.luu("95", che=True)
        self.assertTrue(vct.che_cho_tap(Path("D:/x/G95 - Truyện"), False, log=logs.append))
        self.assertIn("CHE chữ Trung", logs[0])
        vct.luu("95", che=False)
        self.assertFalse(vct.che_cho_tap(Path("D:/x/G95 - Truyện"), True))
        self.assertTrue(vct.che_cho_tap(Path("D:/x/output"), True))  # không ra số tập → ô chung

    def test_route_luu_va_khung(self):
        html = self.c.get("/partials/chinhtruoc?ep=95").text
        self.assertIn('id="ctChe" >', html)                           # ô có sẵn, chưa tick
        self.assertIn("✂ Che chữ Trung cháy sẵn", html)
        self.assertIn("const CHE_TREN = 0.0800, CHE_DUOI = 0.1300", html)
        self.assertIn('const KIEU = "kin"', html)
        self.assertIn('id="ctThanhTren"', html)
        self.assertIn('fd.append("che"', html)
        self.assertIn("ⓘ Hiện giải thích", html)                      # khung gọn: giải thích ẩn sau nút
        self.assertIn("#ctPanel:not(.gt) .ct-o > p.hint", html)
        d = self.c.post("/chinhtruoc/luu", data={"ep": "95", "zoom": "120", "lat": "0", "che": "1",
                                                 "hd_mau": "khong"}).json()
        self.assertIs(d["rieng"]["che"], True)
        html = self.c.get("/partials/chinhtruoc?ep=95").text
        self.assertIn('id="ctChe" checked>', html)
        self.assertIn("Đang lấy theo <b>riêng</b>. 📌 Mặc định đã lưu: <b>chưa có (theo ô ✂ chung", html)
        d = self.c.post("/chinhtruoc/macdinh", data={"zoom": "120", "lat": "0", "che": "1", "hd_mau": "khong",
                                                     "kw": "1920", "kh": "1080"}).json()
        self.assertIs(d["mac_dinh"]["che"], True)
        self.assertIn("che chữ", self.c.get("/partials/chinhtruoc?ep=95").text)
        # Khung cũ không gửi che → không ghi khoá.
        d = self.c.post("/chinhtruoc/luu", data={"ep": "95", "zoom": "120", "lat": "0", "hd_mau": "khong"}).json()
        self.assertNotIn("che", d["rieng"])
        # Ô ✂ chung bật, tập chưa có gì riêng / mặc định → khung mở lên đã tick, ghi "chung".
        vct.FILE.unlink()
        self.opts["che_chu_trung"] = True
        html = self.c.get("/partials/chinhtruoc?ep=95").text
        self.assertIn('id="ctChe" checked>', html)
        self.assertIn("đang che)", html)

    def test_kieu_bo_cuc_theo_video(self):
        with patch.object(server, "_ct_kich_thuoc", lambda p: (1080, 1920)):
            self.assertIn('const KIEU = "bia"', self.c.get("/partials/chinhtruoc?ep=95").text)
        with patch.object(server, "_ct_kich_thuoc", lambda p: (1440, 1080)):
            self.assertIn('const KIEU = "bia"', self.c.get("/partials/chinhtruoc?ep=95").text)

    def test_o_tick_nhanh_tu_nguon(self):
        r = self.c.post("/chinhtruoc/tu-nguon", data={"bat": "1"})
        self.assertEqual(r.json(), {"ok": True, "tu_nguon": True})
        self.assertIs(self.opts["ngang_tu_nguon"], True)
        self.assertEqual(self.c.post("/chinhtruoc/tu-nguon", data={"bat": "0"}).json()["tu_nguon"], False)
        self.assertEqual(self.c.post("/chinhtruoc/tu-nguon", data={"bat": ""}).status_code, 400)
        self.assertIs(self.opts["ngang_tu_nguon"], False)             # yêu cầu hỏng không đổi cài đặt

    def test_o_tick_nhanh_nam_tren_bang_tap(self):
        from jinja2 import Environment, FileSystemLoader
        env = Environment(loader=FileSystemLoader(str(REPO / "myvoice" / "web" / "templates")))
        for ctx, tick in (({"tu_nguon": True}, True), ({"opts": {"ngang_tu_nguon": True}}, True),
                          ({"tu_nguon": False}, False), ({}, False)):
            html = env.get_template("_batch_bang.html").render(rows=[], step_labels={}, **ctx)
            o = html.find('id="tuNguonNhanh"')
            self.assertGreater(o, 0)
            self.assertLess(o, html.find("Chọn tập trong kịch_bản/</h2>"))      # nằm TRÊN tên khối
            self.assertEqual('id="tuNguonNhanh" checked>' in html, tick, ctx)
            self.assertNotIn('name="ngang_tu_nguon"', html)                       # không gửi kèm form của trang


if __name__ == "__main__":
    unittest.main()
