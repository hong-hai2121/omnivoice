# -*- coding: utf-8 -*-
"""🎛 Chỉnh trước video nguồn theo tập (08/12/2026 — user: "sau khi tải có thể ấn xem trước mỗi
video và chèn icon che đi vào video gốc, các icon giống bên myvideo; chỉnh phóng to và lật").
Kiểm: sổ chinh_truoc.json (scripts/video_chinhtruoc.py), chuỗi filter ffmpeg của video_khung,
và các route web (khung, phát file, lưu, bỏ). Không chạy ffmpeg, không mở app nào."""
import sys
import tempfile
import unittest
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
        self.assertEqual((hl["zoom"], hl["lat"], hl["tu"]), (150, True, {"zoom": "mặc định", "lat": "mặc định", "hinhdan": "mặc định"}))
        self.assertEqual(hl["hinhdan"], {"mau": "live_ngang.png", "x": 1050, "y": 40, "w": 360})
        self.assertEqual(vct.ap_dung("3", 120, False, kich_thuoc=(1440, 1080)), (150, True, (self.png, 1050, 40, 360)))
        self.assertEqual(vct.ap_dung("3", 120, False)[2], (self.png, 1400, 40, 480))   # không biết cỡ → giữ nguyên
        # Riêng tập đè mặc định; "không dán" riêng thắng hình dán mặc định.
        vct.luu("3", zoom=110, hinhdan_tat=True)
        hl = vct.hieu_luc("3", 120, False, (1920, 1080))
        self.assertEqual((hl["zoom"], hl["lat"], hl["hinhdan"]), (110, True, None))
        self.assertEqual(hl["tu"], {"zoom": "riêng", "lat": "mặc định", "hinhdan": "riêng"})
        # Mặc định "không dán" + không lật → tập khác theo đó, zoom về ô chung khi mặc định không ghi zoom.
        vct.luu_mac_dinh(lat=False, hinhdan_tat=True)
        self.assertEqual(vct.ap_dung("4", 125, True), (125, False, None))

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
        self.assertTrue(f.startswith("split[nm1][nm2];[nm1]scale=1920:1080:force_original_aspect_ratio=increase"))
        self.assertIn("gblur=sigma=", f)
        self.assertIn("[nm2]scale=-2:1080:flags=lanczos,crop=min(iw\\,1920):min(ih\\,1080)[giua]", f)
        self.assertTrue(f.endswith("[nen][giua]overlay=(W-w)/2:(H-h)/2:shortest=0"))
        self.assertNotIn("unsharp", f)
        f2, z2, _ = video_khung.loc_nen_mo(1920, 1080, 1.2, che=True)
        self.assertEqual(z2, 1.2)
        self.assertIn("[nm2]crop=iw:ih*0.7900:0:ih*0.08,scale=-2:1296:flags=lanczos,unsharp", f2)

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
        self.assertIn("📌 Lưu làm mặc định cho mọi tập", html)
        # Khung xem trước = bản ngang 16:9 (video mock 1920×1080 → không nền mờ, giữa 100 %).
        self.assertIn('style="aspect-ratio: 16 / 9;', html)
        self.assertNotIn('id="ctNen"', html)
        self.assertIn('id="ctZoom" style="left: 0.000%; width: 100.000%; top: 0.000%; height: 100.000%"', html)
        self.assertIn('class="ct-vungdoc" style="left: 21.875%; width: 56.250%"', html)
        self.assertNotIn("Về cài đặt chung", html)
        self.assertEqual(self.c.post("/chinhtruoc/macdinh", data={"hd_mau": "khongco.png"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
