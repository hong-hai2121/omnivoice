# -*- coding: utf-8 -*-
"""🎛 CHỈNH TRƯỚC của myvideo (18/11/2026): nguồn vừa nạp hiện thành hàng chờ ở bảng Kết
quả, tick + nút 🎛 mở khung xem trước (phóng to · dải che mờ · âm lượng tiếng gốc), 🧪 chạy
thử 3 phút đầu (①②③④ từ 03/12/2026 — bản thử có sub chữ + che mờ + tiếng như video thật); 💾 ghi vào đúng
các khoá bước ④ đọc, dải che lưu theo từng video.

Server chạy qua TestClient (không mở cổng); cài đặt, kho vùng che, bản xem trước và thư
mục output đều trỏ sang thư mục tạm — không đụng dữ liệu thật. Video thử dựng bằng ffmpeg."""
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
with patch.object(threading.Thread, "start", lambda self: None):     # không bật luồng nền
    from myvideo.web import chinhtruoc as ct, server as sv, steps as st
from starlette.testclient import TestClient  # noqa: E402

LINK = "https://www.bilibili.com/video/BV1xx411c7mD"


def _ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


class ChinhTruocTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ct_"))
        cls.out = cls.tmp / "output"
        cls.out.mkdir()
        (cls.tmp / "web_settings.json").write_text("{}", encoding="utf-8")
        cls.xep = []
        cls._va = [patch.object(sv, "SETTINGS_FILE", cls.tmp / "web_settings.json"),
                   patch.object(sv, "OUTPUT_DIR", cls.out), patch.object(st, "OUTPUT_DIR", cls.out),
                   patch.object(ct, "KHO_FILE", cls.tmp / "chinh_truoc.json"),
                   patch.object(ct, "XEM_DIR", cls.tmp / "xemtruoc"),
                   patch.object(sv.q, "enqueue", lambda title, steps: cls.xep.append((title, steps)))]
        for p in cls._va:
            p.start()
        cls.src = cls.tmp / "Tap Moi.mp4"            # 320×180, 3 giây, có tiếng
        _ffmpeg("-f", "lavfi", "-i", "testsrc=size=320x180:rate=10", "-f", "lavfi", "-i",
                "sine=frequency=440", "-t", "3", "-pix_fmt", "yuv420p", "-c:v", "libx264",
                "-c:a", "aac", str(cls.src))
        cls.c = TestClient(sv.app)
        cls.c.cookies.set(sv.COOKIE, sv.TOKEN)
        cls.mid = f"src:{cls.src}"

    @classmethod
    def tearDownClass(cls):
        for p in cls._va:
            p.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.xep.clear()

    # ── nguồn chờ ────────────────────────────────────────────────────────────
    def test_1_nap_nguon_hien_thanh_hang_cho_tick_duoc(self):
        r = self.c.post("/nguon/nap", data={"sources": f"{self.src}\nC:\\Us\nC:\\khong\\co.mp4\n{LINK}"})
        self.assertEqual(r.json(), {"them": 2})                 # dòng gõ dở / file không có: bỏ
        self.assertEqual(self.c.post("/nguon/nap", data={"sources": str(self.src)}).json(), {"them": 0})
        bang = self.c.get("/partials/bang").text
        self.assertIn('class="hangcho"', bang)
        self.assertIn("Tap Moi.mp4", bang)
        self.assertIn("BV1xx411c7mD", bang)
        self.assertRegex(bang, r'class="tickv" value="src:[^"]*Tap Moi\.mp4"')
        self.assertIn("link chưa tải về máy", bang)
        self.assertNotIn("<form", bang)                         # khối nằm trong form chính

    def test_2_trang_chinh_co_nut_va_khung_dung_cho(self):
        html = self.c.get("/").text
        self.assertRegex(html, r'(?s)id="nutChinhTruoc".*?📂 Mở thư mục')
        self.assertLess(html.find('id="bang"'), html.find('id="chinhtruoc"'))
        self.assertLess(html.find('id="chinhtruoc"'), html.find('id="bangfile"'))
        self.assertLess(html.find('id="chinhtruoc"'), html.find("📁 File mới trong output"))
        # 📁 File mới: khối THU GỌN — <details> đóng sẵn (không có open), danh sách nằm bên trong;
        # chỉ dòng tiêu đề (kèm nút 🗑 Clear nếu có file) hiện ra.
        tep = self.c.get("/partials/file")
        self.assertEqual(tep.status_code, 200)
        the = re.search(r"<details[^>]*id=\"fileMoi\"[^>]*>", tep.text).group()
        self.assertNotIn("open", the)
        self.assertLess(tep.text.find("<summary"), tep.text.find("📁 File mới trong output"))
        self.assertLess(tep.text.find("</summary>"), tep.text.find("Xoá chỉ đưa vào Thùng rác"))
        self.assertNotIn("<form", tep.text)

    # ── khung xem trước của nguồn CHƯA chạy ─────────────────────────────────
    def test_3_khung_xem_truoc_nguon_chua_chay(self):
        """Luồng user chốt 20/11/2026: chọn video để chỉnh trước là CẮT NGAY clip gốc 3 phút và cho
        xem clip đó — chưa nhận diện / lồng tiếng gì; bấm 🧪 mới chạy."""
        clip = self.out / "Tap Moi" / "thu3p" / "Tap Moi_thu3p.mp4"   # 05/12/2026: trong thư mục video
        # Hỏi trạng thái / lưu chỉnh KHÔNG được tự cắt clip — chỉ lúc MỞ khung mới cắt.
        self.assertEqual(sv._ct_muc(self.mid)["loai"], "nguon")
        self.assertFalse(clip.exists())
        panel = self.c.get("/partials/chinhtruoc", params={"id": self.mid}).text
        self.assertTrue(clip.is_file())                          # mở khung = cắt sẵn clip gốc
        self.assertEqual(self.xep, [])                           # …và CHƯA xếp việc gì vào hàng đợi
        self.assertIn("clip gốc 3 phút đầu", panel)
        self.assertIn("🧪 Chạy thử 3 phút ở tốc độ 0.7x (nhận diện + dịch + lồng tiếng + dựng sub)", panel)
        # 📋 Thư mục bản thử (06/12/2026): khung + hàng chờ ở bảng đều có nút chép đường dẫn <tên>/thu3p.
        self.assertIn('data-copy="' + str(clip.parent) + '"', panel)
        self.assertIn("📋 Thư mục bản thử", panel)
        self.assertEqual(sv._thu_dir("Tap Moi"), str(clip.parent))
        self.assertEqual(sv._thu_dir("../x"), "")
        bang = self.c.get("/partials/bang").text
        self.assertIn("📋 Thư mục bản thử", bang)
        self.assertIn('data-copy="' + str(clip.parent) + '"', bang)
        m = sv._ct_muc(self.mid)
        self.assertEqual((m["loai"], m["w"], m["h"], m["co_thu"]), ("clip", 320, 180, False))
        self.assertFalse(m["co_vung"])
        self.assertEqual([(b["key"], b["dang"]) for b in m["cac_ban"]], [("clip", True), ("nguon", False)])
        self.assertTrue(m["video_url"].startswith("/chinhtruoc/tep?f=Tap%20Moi/thu3p/Tap%20Moi_thu3p.mp4"))
        r = self.c.get(m["video_url"], headers={"Range": "bytes=0-99"})
        self.assertEqual(r.status_code, 206)                    # có Range → tua được
        # Mở lại khung không cắt lại (clip còn mới hơn file nguồn).
        t0 = clip.stat().st_mtime_ns
        self.c.get("/partials/chinhtruoc", params={"id": self.mid})
        self.assertEqual(clip.stat().st_mtime_ns, t0)
        # File nguồn cả bài vẫn xem được qua nút "Xem bản" — phát thẳng, đủ độ dài.
        mn = sv._ct_muc(self.mid, "nguon")
        self.assertTrue(mn["video_url"].startswith("/chinhtruoc/nguon?src="))
        rn = self.c.get(mn["video_url"], headers={"Range": "bytes=0-99"})
        self.assertEqual(rn.headers["content-range"].split("/")[-1], str(self.src.stat().st_size))
        self.assertEqual(list((self.tmp / "xemtruoc").glob("*.mp4")) if (self.tmp / "xemtruoc").exists() else [], [])
        # Bản xem trước thu nhỏ chỉ còn là đường lùi khi trình duyệt không đọc được clip.
        self.assertTrue(m["du_phong_url"].startswith("/chinhtruoc/xem?src="))
        self.assertEqual(self.c.get(m["du_phong_url"], headers={"Range": "bytes=0-99"}).status_code, 206)
        ban = list((self.tmp / "xemtruoc").glob("*.mp4"))
        self.assertEqual(len(ban), 1)
        info = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                               "stream=codec_name,height", "-of", "csv=p=0", str(ban[0])],
                              capture_output=True, text=True).stdout.strip()
        self.assertEqual(info, f"h264,{ct.XEM_CAO}")
        panel = self.c.get("/partials/chinhtruoc", params={"id": self.mid}).text
        for can in ('id="ctVideo"', 'id="ctZoomK"', 'id="ctCheBat"', 'id="ctGocK"', 'id="ctLuu"', 'id="ctThu"',
                    'id="ctDocK"',       # ↕ cột vị trí dọc dưới thanh phóng to
                    'id="ctDayK"'):      # thanh độ dày lớp che mờ
            self.assertIn(can, panel)
        self.assertRegex(panel, r'id="ctGiongK"[^>]*disabled')   # chưa lồng tiếng → khoá thanh giọng
        # Khung nằm TRONG form chính: ô có name sẽ lẫn vào cài đặt lúc bấm ▶ Chạy.
        self.assertIsNone(re.search(r"<(input|select|textarea)[^>]*\sname=", panel))

    def test_4_khung_khong_vo_voi_dau_vao_xau(self):
        for mid, can in ((f"src:{LINK}", "chưa tải về máy"), ("base:../../x", "Không nhận ra video"),
                         ("", "Không nhận ra video")):
            r = self.c.get("/partials/chinhtruoc", params={"id": mid})
            self.assertEqual(r.status_code, 200)
            self.assertIn(can, r.text)
        self.assertIn(self.c.get("/chinhtruoc/tep", params={"f": "../web_settings.json"}).status_code, (400, 404))
        self.assertEqual(self.c.get("/chinhtruoc/xem", params={"src": str(self.tmp / "web_settings.json")}).status_code, 404)

    # ── 💾 áp dụng ──────────────────────────────────────────────────────────
    def test_5_luu_ghi_dung_khoa_buoc_4_doc(self):
        d = self.c.post("/chinhtruoc/luu", data={"id": self.mid, "zoom": "15", "chesub": "1", "y0": "120",
                                                 "y1": "170", "gocdb": "-12", "ttsdb": "4",
                                                 "zoom_y": "-40"}).json()
        s = sv.load_settings()
        self.assertEqual((s["zoom"], s["chesub"], s["gocdb"], s["ttsdb"]), ("15", True, "-12", "4"))
        self.assertEqual((s["zoom_y"], d["zoom_y"]), ("-40", "-40"))      # ↕ vị trí dọc của hình
        self.assertEqual(d["vung"], {"y0": 120, "y1": 170, "w": 320, "h": 180})
        self.assertEqual(ct.vung("tap moi"), d["vung"])
        # Video ① CHƯA có mà lượt dựng ④ của chính bài vẫn nhận đúng dải vừa kéo.
        base = st.base_for(str(self.src), "0.7")
        argv = st._steps_for(["gan"], str(self.src), base, {**sv.DEFAULTS, **s})[0].argv
        self.assertEqual(argv[argv.index("--vung") + 1], "120:170")
        self.assertNotIn("--che-sub-goc", argv)
        self.assertEqual(argv[argv.index("--zoom") + 1], "15")
        self.assertIn("--zoom-y=-40", argv)                      # viết liền: số âm không bị đọc thành cờ
        self.assertEqual(argv[argv.index("--goc-db") + 1], "-12")
        self.assertEqual(argv[argv.index("--tts-db") + 1], "4")
        # Không tạo file/thư mục của bản cả bài sớm (thư mục video đã có vì clip thử nằm trong đó).
        self.assertEqual(list(base.parent.glob(base.name + "*")), [])
        self.assertFalse((base.parent / "DONE").exists())
        # Nấc tận trái của tiếng gốc = "như cũ" (khoá rỗng); tắt che mờ thì không gửi cờ che nào;
        # không phóng thì vị trí dọc về giữa (không có phần dôi nào để dời).
        self.c.post("/chinhtruoc/luu", data={"id": self.mid, "zoom": "0", "chesub": "", "y0": "120",
                                             "y1": "170", "gocdb": "-21", "ttsdb": "0", "zoom_y": "60"})
        s = sv.load_settings()
        self.assertEqual((s["zoom"], s["chesub"], s["gocdb"], s["ttsdb"]), ("", False, "", "0"))
        self.assertEqual(s["zoom_y"], "0")
        argv = st._steps_for(["gan"], str(self.src), base, {**sv.DEFAULTS, **s})[0].argv
        self.assertNotIn("--vung", argv)
        self.assertNotIn("--che-sub-goc", argv)
        self.assertFalse(any(a.startswith("--zoom") for a in argv))

    def test_5d_lat_ngang_luu_chung_va_xuong_buoc_4(self):
        """↔ Lật ngang (06/12/2026): ô ở khung 🎛 ghi khoá chung `lat`, bước ④ nhận --lat (hflip),
        thumbnail cũng lật; khung bản cũ không gửi ô này thì không đụng số đã lưu."""
        luu = {"id": self.mid, "zoom": "0", "chesub": "1", "y0": "120", "y1": "170", "gocdb": "-21", "ttsdb": "0"}
        d = self.c.post("/chinhtruoc/luu", data={**luu, "lat": "1"}).json()
        self.assertTrue(d["lat"])
        s = sv.load_settings()
        self.assertTrue(s["lat"])
        base = st.base_for(str(self.src), "0.7")
        argv = st._steps_for(["gan"], str(self.src), base, {**sv.DEFAULTS, **s})[0].argv
        self.assertIn("--lat", argv)
        self.assertIn("--lat", st.thumb_steps(["x/video_x0.7"], lat=True)[1][0].argv)
        self.assertNotIn("--lat", st.thumb_steps(["x/video_x0.7"])[1][0].argv)
        self.c.post("/chinhtruoc/luu", data=luu)                       # khung cũ: không gửi lat
        self.assertTrue(sv.load_settings()["lat"])
        self.c.post("/chinhtruoc/luu", data={**luu, "lat": "0"}).json()
        s = sv.load_settings()
        self.assertFalse(s["lat"])
        argv = st._steps_for(["gan"], str(self.src), base, {**sv.DEFAULTS, **s})[0].argv
        self.assertNotIn("--lat", argv)
        # Khung xem trước có ô ↔ và khối ④ của trang chính có ô cùng khoá.
        h = self.c.get("/partials/chinhtruoc?id=" + self.mid).text
        self.assertIn('id="ctLat"', h)
        self.assertIn('name="lat"', self.c.get("/").text)

    def test_5e_hinh_dan_che_logo_rieng_chung_va_xuong_buoc_4(self):
        """🏷 Hình dán (06/12/2026, user: 3–5 mẫu LIVE/ĐĂNG KÝ che logo, kéo thả ở 🎛, áp cả
        video): khung liệt kê mẫu PNG; lưu hd_* → bản riêng của video → bước ④ nhận
        --hinhdan FILE:x:y:w (bản dọc theo luôn); tick "mọi video" → bản chung cho video chưa
        có bản riêng; ✕ Không dán riêng không rơi về bản chung; khung cũ không gửi → không đụng."""
        import hinhdan_thietke as hdt
        hd_dir = self.tmp / "hinhdan"
        hd_dir.mkdir(exist_ok=True)
        with patch.object(hdt, "HINHDAN_DIR", hd_dir), patch.object(st, "HINHDAN_DIR", hd_dir),              patch.object(sv.kh, "hien_tai", lambda: ""):                 # không ghi ten.txt vào hồ sơ kênh thật
            ds = hdt.ve_tat_ca("Kênh Thử", out_dir=hd_dir)
            self.assertGreaterEqual(len(ds), 3)
            self.assertTrue(any("doc" in p.name for p in ds) and any("ngang" in p.name for p in ds))
            h = self.c.get("/partials/chinhtruoc?id=" + self.mid).text
            self.assertIn('id="ctHd"', h)                                     # lớp kéo thả trên hình
            self.assertIn('data-mau="live_ngang.png"', h)                     # nút chọn mẫu
            self.assertIn('id="ctHdChung"', h)
            # 06/12/2026 (user): ô hình dán nằm CUỐI khung (sau ô giọng đọc), có nút ⓘ giải thích.
            self.assertGreater(h.index("🏷 Hình dán che logo"), h.index("🗣 Âm lượng giọng đọc"))
            self.assertIn('id="ctGiaiThich"', h)
            self.assertIn("#ctPanel:not(.gt) .ct-o > p.hint", h)
            self.assertIn('class="hint ct-gt" id="ctTrangThai"', h)
            r = self.c.get("/hinhdan/tep?f=live_ngang.png")
            self.assertEqual((r.status_code, r.headers["content-type"]), (200, "image/png"))
            self.assertEqual(self.c.get("/hinhdan/tep?f=../web_settings.json").status_code, 400)
            # cùng dải che như test_5d để không làm mất --vung mà test_6 trông đợi
            luu = {"id": self.mid, "zoom": "0", "chesub": "1", "y0": "120", "y1": "170", "gocdb": "-21", "ttsdb": "0"}
            base = st.base_for(str(self.src), "0.7")
            argv_cua = lambda: st._steps_for(["gan"], str(self.src), base, {**sv.DEFAULTS, **sv.load_settings()})[0].argv  # noqa: E731
            self.assertNotIn("--hinhdan", argv_cua())
            # 1) bản RIÊNG
            d = self.c.post("/chinhtruoc/luu", data={**luu, "hd_mau": "live_ngang.png", "hd_x": "200", "hd_y": "10", "hd_w": "96"}).json()
            self.assertEqual(d["hinhdan"], {"mau": "live_ngang.png", "x": 200, "y": 10, "w": 96})
            self.assertEqual(ct.hinhdan("tap moi")["w"], 96)
            argv = argv_cua()
            self.assertEqual(argv[argv.index("--hinhdan") + 1], f"{hd_dir / 'live_ngang.png'}:200:10:96")
            self.assertIsNone(sv.load_settings().get("hinhdan_chung"))     # chưa tick → không thành bản chung
            self.assertIn("--hinhdan", st._steps_for(["gan"], str(self.src), base,
                                                      {**sv.DEFAULTS, **sv.load_settings(), "doc_short": True})[0].argv)
            # khung cũ không gửi hd_mau → giữ nguyên
            self.c.post("/chinhtruoc/luu", data=luu)
            self.assertEqual(ct.hinhdan("tap moi")["x"], 200)
            # 2) bản CHUNG: video khác (chưa có bản riêng) cũng được dán
            self.c.post("/chinhtruoc/luu", data={**luu, "hd_mau": "dangky_doc.png", "hd_x": "5", "hd_y": "20", "hd_w": "40", "hd_chung": "1"})
            self.assertEqual(sv.load_settings()["hinhdan_chung"]["mau"], "dangky_doc.png")
            argv_khac = st._steps_for(["gan"], str(self.tmp / "Khac.mp4"), st.base_for(str(self.tmp / "Khac.mp4"), "0.7"),
                                      {**sv.DEFAULTS, **sv.load_settings()})[0].argv
            self.assertEqual(argv_khac[argv_khac.index("--hinhdan") + 1], f"{hd_dir / 'dangky_doc.png'}:5:20:40")
            # 3) ✕ Không dán (không tick) → video này tắt riêng, bản chung vẫn còn cho video khác
            d = self.c.post("/chinhtruoc/luu", data={**luu, "hd_mau": "khong"}).json()
            self.assertIsNone(d["hinhdan"])
            self.assertNotIn("--hinhdan", argv_cua())
            self.assertTrue(ct.hinhdan_tat("tap moi"))
            self.assertEqual(sv.load_settings()["hinhdan_chung"]["mau"], "dangky_doc.png")
            self.assertIn('id="ctHdNguon">riêng video này<', self.c.get("/partials/chinhtruoc?id=" + self.mid).text)
            # 4) ✕ Không dán + tick chung → xoá bản chung
            self.c.post("/chinhtruoc/luu", data={**luu, "hd_mau": "khong", "hd_chung": "1"})
            self.assertIsNone(sv.load_settings()["hinhdan_chung"])
            # 5) mẫu không còn file / tên lạ → bỏ qua, không gửi cờ
            ct.luu_hinhdan("tap moi", {"mau": "matroi.png", "x": 1, "y": 1, "w": 50})
            self.assertNotIn("--hinhdan", argv_cua())
            self.assertIsNone(ct.doc_hinhdan({"mau": "../x.png", "x": 0, "y": 0, "w": 50}))
            self.assertIsNone(ct.doc_hinhdan({"mau": "a.png", "x": 0, "y": 0, "w": 4}))
            # 6) 🎨 vẽ lại theo tên kênh
            d = self.c.post("/hinhdan/tao", data={"ten": "Kênh Mới"}).json()
            self.assertEqual((d["ok"], d["ten"], len(d["mau"]) >= 3), (True, "Kênh Mới", True))
        ct.luu_hinhdan("tap moi", None)

    def test_5f_logo_kenh_keo_tha_rieng_chung_va_xuong_buoc_4(self):
        """🏷 Logo kênh kéo thả (07/12/2026, user: "phần Chỉnh trước có thể kéo thả logo và to nhỏ
        kích cỡ logo kênh"): khung có lớp #ctLg + ô bật/tắt + ↺ mặc định + "mọi video"; lưu
        lg_* (% khung) → bản riêng → bước ④ nhận --logo-vitri X:Y:W cạnh --logo (bản dọc theo
        luôn); tick chung → bản chung; "mac" → về mặc định (rơi về chung); khung cũ → không đụng."""
        from PIL import Image
        kenh_dir = self.tmp / "kenh"
        (kenh_dir / "thu").mkdir(parents=True, exist_ok=True)
        Image.new("RGBA", (100, 50), (255, 0, 0, 255)).save(kenh_dir / "thu" / "logo.png")
        with patch.object(sv.kh, "KENH_DIR", kenh_dir), patch.object(sv.kh, "SETTINGS_FILE", sv.SETTINGS_FILE):
            sv.save_settings({"kenh": "thu", "logo_kenh": True, "logo_file": "logo.png"})
            h = self.c.get("/partials/chinhtruoc?id=" + self.mid).text
            for can in ('id="ctLg"', 'id="ctLgBat" checked', 'id="ctLgMac"', 'id="ctLgTheo"', 'id="ctLgLuuMd"',
                        "Logo kênh — kéo thả, to nhỏ", 'LG_TILE = 0.5', '"/kenh/logo?ten=logo.png'):
                self.assertIn(can, h)
            self.assertIn('id="ctLgNguon">góc phải trên<', h)
            self.assertEqual(self.c.get("/kenh/logo?ten=logo.png").status_code, 200)
            luu = {"id": self.mid, "zoom": "0", "chesub": "1", "y0": "120", "y1": "170", "gocdb": "-21", "ttsdb": "0"}
            base = st.base_for(str(self.src), "0.7")
            argv_cua = lambda: st._steps_for(["gan"], str(self.src), base, {**sv.DEFAULTS, **sv.load_settings()})[0].argv  # noqa: E731
            a0 = argv_cua()
            self.assertIn("--logo", a0)
            self.assertNotIn("--logo-vitri", a0)                              # chưa kéo → góc phải trên như cũ
            # 1) bản RIÊNG (số thập phân, dấu phẩy cũng nhận)
            d = self.c.post("/chinhtruoc/luu", data={**luu, "lg_x": "12,5", "lg_y": "7", "lg_w": "20", "lg_bat": "1"}).json()
            self.assertEqual(d["logo_vitri"], {"x": 12.5, "y": 7.0, "w": 20.0})
            self.assertTrue(d["logo_kenh"])
            self.assertEqual(ct.logo("tap moi"), {"x": 12.5, "y": 7.0, "w": 20.0})
            self.assertEqual(ct.vung("tap moi")["y0"], 120)                   # dải che vẫn lưu cùng lượt
            a1 = argv_cua()
            self.assertEqual(a1[a1.index("--logo-vitri") + 1], "12.5:7:20")
            self.assertEqual(a1.index("--logo-vitri"), a1.index("--logo") + 2)
            self.assertIsNone(sv.load_settings().get("logo_vitri"))
            doc = st._steps_for(["gan"], str(self.src), base, {**sv.DEFAULTS, **sv.load_settings(), "doc_short": True})[0].argv
            self.assertIn("--logo-vitri", doc)
            self.assertIn('id="ctLgNguon">riêng video này<', self.c.get("/partials/chinhtruoc?id=" + self.mid).text)
            # khung cũ không gửi lg_x / lg_bat → không đụng
            d = self.c.post("/chinhtruoc/luu", data=luu).json()
            self.assertNotIn("logo_kenh", d)
            self.assertEqual(ct.logo("tap moi")["x"], 12.5)
            # 2) bản CHUNG + tắt ô logo: video khác (chưa có bản riêng) cũng lấy chỗ này
            d = self.c.post("/chinhtruoc/luu", data={**luu, "lg_x": "50", "lg_y": "60", "lg_w": "10", "lg_chung": "1", "lg_bat": "0"}).json()
            self.assertFalse(d["logo_kenh"])
            self.assertEqual(sv.load_settings()["logo_vitri"], {"x": 50.0, "y": 60.0, "w": 10.0})
            self.assertNotIn("--logo", argv_cua())                            # ô tắt → không logo, không vị trí
            sv.save_settings({"logo_kenh": True})
            khac = self.tmp / "Khac.mp4"
            a_khac = st._steps_for(["gan"], str(khac), st.base_for(str(khac), "0.7"), {**sv.DEFAULTS, **sv.load_settings()})[0].argv
            self.assertEqual(a_khac[a_khac.index("--logo-vitri") + 1], "50:60:10")
            # 3) ↺ mặc định (không tick) → xoá bản riêng, video này rơi về bản chung
            d = self.c.post("/chinhtruoc/luu", data={**luu, "lg_x": "mac", "lg_bat": "1"}).json()
            self.assertIsNone(ct.logo("tap moi"))
            self.assertEqual(d["logo_vitri"], {"x": 50.0, "y": 60.0, "w": 10.0})
            self.assertIn('id="ctLgNguon">mặc định đã lưu<', self.c.get("/partials/chinhtruoc?id=" + self.mid).text)
            # 3b) 📌 Lưu logo làm mặc định (14/12/2026): vị trí đang thấy → bản chung, video đang
            #     mở bỏ bản riêng; tập khác (cả tập sau) theo luôn; 💾 sau đó chỉ đổi video riêng.
            ct.luu_logo("tap moi", {"x": 1, "y": 2, "w": 9})
            d = self.c.post("/chinhtruoc/logo_macdinh", data={"id": self.mid, "lg_x": "90,2", "lg_y": "2.4",
                                                             "lg_w": "8.5", "lg_bat": "1"}).json()
            self.assertEqual(d["logo_vitri"], {"x": 90.2, "y": 2.4, "w": 8.5})
            self.assertEqual(sv.load_settings()["logo_vitri"], {"x": 90.2, "y": 2.4, "w": 8.5})
            self.assertIsNone(ct.logo("tap moi"))
            a_khac = st._steps_for(["gan"], str(khac), st.base_for(str(khac), "0.7"), {**sv.DEFAULTS, **sv.load_settings()})[0].argv
            self.assertEqual(a_khac[a_khac.index("--logo-vitri") + 1], "90.2:2.4:8.5")
            d = self.c.post("/chinhtruoc/luu", data={**luu, "lg_x": "10", "lg_y": "10", "lg_w": "10", "lg_bat": "1"}).json()
            self.assertEqual(ct.logo("tap moi"), {"x": 10.0, "y": 10.0, "w": 10.0})
            self.assertEqual(sv.load_settings()["logo_vitri"], {"x": 90.2, "y": 2.4, "w": 8.5})   # mặc định giữ nguyên
            self.assertEqual(self.c.post("/chinhtruoc/logo_macdinh", data={"id": self.mid, "lg_x": "abc"}).status_code, 400)
            d = self.c.post("/chinhtruoc/luu", data={**luu, "lg_x": "mac", "lg_bat": "1"}).json()   # ↩ theo mặc định
            self.assertEqual(d["logo_vitri"], {"x": 90.2, "y": 2.4, "w": 8.5})
            # 4) ↺ mặc định + tick chung → xoá luôn bản chung → không còn cờ
            d = self.c.post("/chinhtruoc/luu", data={**luu, "lg_x": "mac", "lg_chung": "1", "lg_bat": "1"}).json()
            self.assertIsNone(d["logo_vitri"])
            self.assertIsNone(sv.load_settings()["logo_vitri"])
            self.assertNotIn("--logo-vitri", argv_cua())
            # 5) số lạ → bỏ, không ghi
            self.assertIsNone(ct.doc_logo({"x": 101, "y": 0, "w": 10}))
            self.assertIsNone(ct.doc_logo({"x": 0, "y": 0, "w": 0.5}))
            # 6) hồ sơ chưa có logo → khung báo rõ, không lớp kéo thả có ảnh
            sv.save_settings({"logo_file": "", "kenh": "trong"})
            (kenh_dir / "trong").mkdir(exist_ok=True)
            h = self.c.get("/partials/chinhtruoc?id=" + self.mid).text
            self.assertIn("chưa có file", h)
            self.assertIn('const LG_URL = ""', h)
        sv.save_settings({"kenh": "", "logo_kenh": False, "logo_file": "", "logo_vitri": None})
        ct.luu_logo("tap moi", None)

    def test_5d_co_chu_rieng_theo_dai_che_va_che_suot_video(self):
        """🔍 13/12/2026 (user): bấm 📌 thì chữ bé so với dải che → cỡ chữ riêng video (theo độ
        dày dải) lưu theo video, bước ④ nhận --cochu đè subcochu chung; "chung" = về cỡ khối ④.
        🔒 che suốt video (che_luon, mặc định bật) → --che-khe 0; tắt → không gửi (cách cũ)."""
        luu = {"id": self.mid, "zoom": "0", "chesub": "1", "y0": "120", "y1": "170",
               "gocdb": "-21", "ttsdb": "0", "zoom_y": "0"}
        sv.save_settings({"subcochu": "85"})
        base = st.base_for(str(self.src), "0.7")
        argv_cua = lambda: st._steps_for(["gan"], str(self.src), base, {**sv.DEFAULTS, **sv.load_settings()})[0].argv  # noqa: E731
        try:
            self.assertTrue(sv.DEFAULTS["che_luon"])
            a = argv_cua()
            self.assertEqual(a[a.index("--cochu") + 1], "85")                # chưa có cỡ riêng → cỡ chung
            self.assertEqual(a[a.index("--che-khe") + 1], "0")               # mặc định che suốt video
            d = self.c.post("/chinhtruoc/luu", data={**luu, "cochu": "140", "vitri": "4"}).json()
            self.assertEqual(d["cochu"], 140)
            self.assertEqual(ct.cochu("tap moi"), 140)
            self.assertEqual(ct.vitri("tap moi"), 4)
            a = argv_cua()
            self.assertEqual(a[a.index("--cochu") + 1], "140")
            self.assertEqual(a.count("--cochu"), 1)
            # Lưu lại dải che không làm mất cỡ chữ riêng; không gửi cochu = không đụng.
            self.assertEqual(self.c.post("/chinhtruoc/luu", data={**luu, "y0": "100"}).json()["cochu"], 140)
            self.assertEqual(ct.vung("tap moi")["y0"], 100)
            html = self.c.get("/partials/chinhtruoc", params={"id": self.mid}).text
            self.assertIn("let cochuRieng = 140;", html)
            self.assertIn('id="ctCheLuon" checked', html)
            self.assertIsNone(ct.doc_cochu("300"))
            # "chung" → về cỡ khối ④; tắt 🔒 → không còn --che-khe
            d = self.c.post("/chinhtruoc/luu", data={**luu, "cochu": "chung", "che_luon": "0"}).json()
            self.assertIsNone(d["cochu"])
            self.assertFalse(d["che_luon"])
            a = argv_cua()
            self.assertEqual(a[a.index("--cochu") + 1], "85")
            self.assertNotIn("--che-khe", a)
        finally:
            ct.luu_cochu("tap moi", None)
            ct.luu_vitri("tap moi", None)
            sv.save_settings({"subcochu": "100", "che_luon": True})

    def test_5c_vi_tri_chu_rieng_video_de_so_chung_va_xuong_buoc_4(self):
        """↕ Vị trí chữ (03/12/2026): user không có dải che thì không chỉnh được chỗ chữ cho
        riêng video. Khung 🎛 gửi vitri → lưu theo video, bước ④ nhận --vitri (đè số chung
        khối ④); gửi rỗng = về tự đặt (dùng số chung nếu có); không gửi = không đụng."""
        luu = {"id": self.mid, "zoom": "0", "chesub": "1", "y0": "120", "y1": "170",
               "gocdb": "-21", "ttsdb": "0", "zoom_y": "0"}
        sv.save_settings({"subvitri": "20"})                                 # số CHUNG khối ④
        base = st.base_for(str(self.src), "0.7")
        argv_cua = lambda: st._steps_for(["gan"], str(self.src), base, {**sv.DEFAULTS, **sv.load_settings()})[0].argv  # noqa: E731
        self.assertEqual(argv_cua()[argv_cua().index("--vitri") + 1], "20")  # chưa có số riêng → số chung
        d = self.c.post("/chinhtruoc/luu", data={**luu, "vitri": "35"}).json()
        self.assertEqual(d["vitri"], 35)
        self.assertEqual(ct.vitri("tap moi"), 35)
        self.assertEqual(ct.vung("tap moi")["y0"], 120)                      # dải che vẫn lưu cùng lượt
        argv = argv_cua()
        self.assertEqual(argv[argv.index("--vitri") + 1], "35")              # số riêng đè số chung
        self.assertEqual(argv.count("--vitri"), 1)
        self.assertEqual(argv[argv.index("--vung") + 1], "120:170")
        # Không gửi vitri (khung bản cũ) → giữ nguyên số riêng.
        self.assertEqual(self.c.post("/chinhtruoc/luu", data=luu).json()["vitri"], 35)
        self.assertEqual(ct.vitri("tap moi"), 35)
        # Khung hiện thanh + dòng chữ mẫu, nạp đúng số riêng; nhật ký ghi rõ.
        html = self.c.get("/partials/chinhtruoc", params={"id": self.mid}).text
        self.assertIn('id="ctVitriK"', html)
        self.assertIn('id="ctSub"', html)
        self.assertIn('id="ctVitriTu"', html)
        self.assertRegex(html, r'id="ctVitriK"[^>]*value="35"')
        self.assertIn("let vitriRieng = 35;", html)
        self.assertIn("const VITRI_CHUNG = 20;", html)
        # "tu" = về tự đặt: xoá số riêng, bước ④ quay về số chung; dải che không mất.
        # (Không dùng ô rỗng: FastAPI coi ô form rỗng là không gửi → sẽ giữ nguyên số cũ.)
        self.assertEqual(self.c.post("/chinhtruoc/luu", data={**luu, "vitri": ""}).json()["vitri"], 35)
        d = self.c.post("/chinhtruoc/luu", data={**luu, "vitri": "tu"}).json()
        self.assertIsNone(d["vitri"])
        self.assertIsNone(ct.vitri("tap moi"))
        self.assertEqual(ct.vung("tap moi")["y0"], 120)
        self.assertEqual(argv_cua()[argv_cua().index("--vitri") + 1], "20")
        html = self.c.get("/partials/chinhtruoc", params={"id": self.mid}).text
        self.assertIn("let vitriRieng = null;", html)
        # Không có số chung lẫn số riêng → không gửi --vitri (bước ④ tự đặt theo dải che).
        sv.save_settings({"subvitri": ""})
        self.assertNotIn("--vitri", argv_cua())
        html = self.c.get("/partials/chinhtruoc", params={"id": self.mid}).text
        self.assertIn("const VITRI_CHUNG = null;", html)

    def test_5b_nut_chay_mang_du_muc_da_ap_dung(self):
        """User báo 24/11/2026: 💾 Áp dụng rồi bấm ▶ Chạy tất cả mà video ra MẤT tiếng gốc, hình cắt
        giữa. Mức tiếng gốc / giọng đọc và vị trí dọc không có ô trong form chính — /chay phải dựng
        lệnh từ cài đặt đã trộn, không phải riêng các ô của form."""
        cu = (self.tmp / "web_settings.json").read_text(encoding="utf-8")
        try:
            self.c.post("/chinhtruoc/luu", data={"id": self.mid, "zoom": "10", "chesub": "1", "y0": "120",
                                                 "y1": "170", "gocdb": "-14", "ttsdb": "3", "zoom_y": "90"})
            r = self.c.post("/chay", data={"start": "tatca", "sources": str(self.src), "speed": "0.7",
                                           "model": "medium", "zoom": "10", "chesub": "1", "thaytieng": "1"},
                            headers={"hx-request": "true"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(len(self.xep), 1)
            gan = next(b.argv for b in self.xep[0][1] if any("video_gansub_cung.py" in a for a in b.argv))
            self.assertEqual(gan[gan.index("--goc-db") + 1], "-14")          # tiếng gốc còn, lót dưới giọng đọc
            self.assertEqual(gan[gan.index("--tts-db") + 1], "3")
            self.assertEqual(gan[gan.index("--zoom") + 1], "10")
            self.assertIn("--zoom-y=90", gan)                                # hình dịch lên như đã kéo
            self.assertEqual(gan[gan.index("--vung") + 1], "120:170")
            # …và bấm ▶ không xoá mấy mức đó khỏi cài đặt đang lưu.
            s = sv.load_settings()
            self.assertEqual((s["gocdb"], s["ttsdb"], s["zoom_y"]), ("-14", "3", "90"))
            # Tab 🔊 cũng lưu riêng (chuẩn hoá tiếng gốc) → ▶ Chạy phải mang theo.
            self.xep.clear()
            self.c.post("/amthanh/luu", data={"gocdb": "-6", "gocnorm": "1", "ttsdb": "0"})
            self.c.post("/chay", data={"start": "tatca", "sources": str(self.src), "speed": "0.7",
                                       "model": "medium", "thaytieng": "1"}, headers={"hx-request": "true"})
            gan = next(b.argv for b in self.xep[0][1] if any("video_gansub_cung.py" in a for a in b.argv))
            self.assertEqual(gan[gan.index("--goc-db") + 1], "-6")
            self.assertIn("--goc-norm", gan)
            self.assertNotIn("--tts-db", gan)
        finally:
            (self.tmp / "web_settings.json").write_text(cu, encoding="utf-8")

    def test_5a_chieu_rong_lop_che_khong_phu_het_be_ngang(self):
        """User yêu cầu 20/11/2026: chiều rộng lớp che mờ chỉnh được, không nhất thiết phủ hết bề
        ngang — lưu theo từng video (x0/x1), bước ④ nhận qua --vung y0:y1:x0:x1."""
        luu = {"id": self.mid, "zoom": "0", "chesub": "1", "y0": "120", "y1": "170", "gocdb": "-21", "ttsdb": "0"}
        base = st.base_for(str(self.src), "0.7")
        lenh = lambda: st._steps_for(["gan"], str(self.src), base, {**sv.DEFAULTS, **sv.load_settings()})[0].argv  # noqa: E731
        d = self.c.post("/chinhtruoc/luu", data={**luu, "x0": "60", "x1": "260"}).json()
        self.assertEqual(d["vung"], {"y0": 120, "y1": 170, "w": 320, "h": 180, "x0": 60, "x1": 260})
        self.assertEqual(ct.ngang(ct.vung("tap moi")), (60, 260))
        m = sv._ct_muc(self.mid)
        self.assertEqual((m["x0"], m["x1"]), (60, 260))
        argv = lenh()
        self.assertEqual(argv[argv.index("--vung") + 1], "120:170:60:260")
        # Khung: thanh chiều rộng + thanh vị trí ngang + hai nút có chữ + mép kéo trái/phải.
        panel = self.c.get("/partials/chinhtruoc", params={"id": self.mid}).text
        for can in ('id="ctRongK"', 'id="ctNgangK"', 'data-mep="trai"', 'data-mep="phai"',
                    "↔ Chiều rộng lớp che mờ", "↔ Phủ hết bề ngang", "↺ Về giữa",
                    "📌 Chữ đè lên dải che", 'addEventListener("htmx:confirm"'):   # 06/12/2026: nút 📌 + 🧪 tự lưu trước
            self.assertIn(can, panel)
        # Mép kéo trái/phải KHÔNG được mang tên lớp của hai cột khung (ct-trai / ct-phai): trùng tên
        # là luật CSS của mép (rộng 12px) bóp luôn hai cột — đã gặp lúc viết, ảnh chụp mới lộ ra.
        self.assertEqual(len(re.findall(r'class="ct-(?:trai|phai)"', panel)), 2)
        self.assertNotRegex(panel, r"\.ct-(?:trai|phai)\b[^{}]*\{")
        self.assertRegex(panel, r'id="ctRongK" min="16" max="320" step="1" value="200"')
        self.assertRegex(panel, r'id="ctNgangK" min="0" max="120" step="1" value="60"')
        self.assertIn("let x0 = 60, x1 = 260;", panel)
        self.assertIsNone(re.search(r"<(input|select|textarea)[^>]*\sname=", panel))
        # Lưu mà KHÔNG gửi x (gọi kiểu cũ) hoặc gửi khoảng hẹp vô lý → giữ khoảng ngang đang lưu.
        for them in ({}, {"x0": "100", "x1": "104"}):
            d = self.c.post("/chinhtruoc/luu", data={**luu, "y0": "118", **them}).json()
            self.assertEqual((d["vung"]["y0"], d["vung"]["x0"], d["vung"]["x1"]), (118, 60, 260))
        # Kéo về phủ hết bề ngang → bản ghi và lệnh bước ④ y như trước khi có chức năng này.
        d = self.c.post("/chinhtruoc/luu", data={**luu, "x0": "0", "x1": "320"}).json()
        self.assertEqual(d["vung"], {"y0": 120, "y1": 170, "w": 320, "h": 180})
        self.assertIsNone(ct.ngang(ct.vung("tap moi")))
        argv = lenh()
        self.assertEqual(argv[argv.index("--vung") + 1], "120:170")
        m = sv._ct_muc(self.mid)
        self.assertEqual((m["x0"], m["x1"]), (0, 320))
        # Vùng lưu lúc khung hình cỡ khác (nguồn bị thay bản khác cỡ) → co cả hai chiều theo tỉ lệ.
        ct.luu_vung("tap moi", 240, 340, 640, 360, 120, 520)
        m = sv._ct_muc(self.mid)
        self.assertEqual((m["y0"], m["y1"], m["x0"], m["x1"]), (120, 170, 60, 260))
        ct.luu_vung("tap moi", 120, 170, 320, 180)

    # ── 🧪 chạy thử 3 phút → bản lồng tiếng ─────────────────────────────────
    def test_6_chay_thu_3_phut_roi_chinh_am_luong_giong(self):
        r = self.c.post("/chinhtruoc/thu", data={"ct_id": self.mid}, headers={"hx-request": "true"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(self.xep), 1)
        ten, buoc = self.xep[0]
        self.assertIn("thử 3 phút", ten)
        clip = self.out / "Tap Moi" / "thu3p" / "Tap Moi_thu3p.mp4"   # 05/12/2026: trong thư mục video
        # Clip gốc đã cắt lúc mở khung (test_3) → việc chạy thử DÙNG LẠI, không có bước cắt đè
        # (khung có thể đang phát chính clip đó).
        lenh = [" ".join(b.argv) for b in buoc]
        # 03/12/2026: chạy TRỌN ① ② ③ ④ (user: bản thử phải có sub chữ + che mờ + tiếng như
        # video thật) — không cắt lại vì clip đã có.
        self.assertEqual(len(lenh), 4)
        self.assertIn(str(clip), buoc[0].argv)                   # ① chạy trên chính clip 3 phút
        self.assertIn("①②③④", ten)
        # Chưa có clip (link vừa tải, file nguồn đổi) thì việc tự cắt 180 giây đầu trước.
        cu = clip.read_bytes()
        clip.unlink()
        _t, b4, _e = st.build("thu3p", str(self.src), {**sv.DEFAULTS, **sv.load_settings()})
        cat = b4[0].argv
        self.assertEqual((len(b4), cat[cat.index("-t") + 1], cat[-1]), (5, "180", str(clip)))
        clip.write_bytes(cu)
        buoc = [None] + buoc                                     # giữ chỉ số ①=1 ②=2 ③=3 ④=4 cho phần dưới
        self.assertIn("video_chamlai_srt.py", lenh[0])
        self.assertIn("dich_srt.py", lenh[1])
        self.assertIn("taogiong_srt.py", lenh[2])
        self.assertIn("video_gansub_cung.py", lenh[3])
        # ④ của bản thử lấy dải che / vị trí chữ theo khoá của VIDEO THẬT (bỏ đuôi _thu3p).
        ct.luu_vung("tap moi", 120, 170, 320, 180)
        ct.luu_vitri("tap moi", 33)
        _t, b5, _e = st.build("thu3p", str(self.src), {**sv.DEFAULTS, **sv.load_settings()})
        gan = [a for a in b5[-1].argv]
        self.assertEqual(gan[gan.index("--vung") + 1], "120:170")
        self.assertEqual(gan[gan.index("--vitri") + 1], "33")
        ct.luu_vitri("tap moi", None)
        ct.bo_vung("tap moi")
        # Bấm 🧪 = làm lại bản thử TỪ ĐẦU theo cài đặt mới: nhận diện lại + đọc lại mọi câu.
        self.assertIn("--redo-asr", buoc[1].argv)
        self.assertIn("--redo-tts", lenh[2])
        tt = self.c.get("/chinhtruoc/trangthai", params={"id": self.mid}).json()
        self.assertEqual((tt["long_tieng"], tt["ban_thu"], tt["thu"]["dang"]), (False, 0, False))
        # Việc chạy thử đang nằm trong hàng đợi → khung biết đang ở bước nào / đang đợi thứ mấy.
        viec = {"id": 1, "title": ten, "status": "running", "step_index": 1, "step_total": 4,
                "step_label": "① Chậm video + SRT tiếng Trung"}
        with patch.object(sv.q, "state", lambda: {"current": viec, "pending": [], "history": []}):
            tt = self.c.get("/chinhtruoc/trangthai", params={"id": self.mid}).json()
        self.assertEqual(tt["thu"], {"dang": True, "buoc": "① Chậm video + SRT tiếng Trung (2/4)", "cuoi": ""})
        with patch.object(sv.q, "state", lambda: {"current": {**viec, "title": "việc khác"},
                                                  "pending": [viec], "history": []}):
            self.assertIn("thứ 1", self.c.get("/chinhtruoc/trangthai", params={"id": self.mid}).json()["thu"]["buoc"])
        with patch.object(sv.q, "state", lambda: {"current": None, "pending": [],
                                                  "history": [{**viec, "status": "failed"}]}):
            self.assertEqual(self.c.get("/chinhtruoc/trangthai", params={"id": self.mid}).json()["thu"],
                             {"dang": False, "buoc": "", "cuoi": "failed"})

        # Giả lập bản thử chạy xong: video ① + audio giọng đọc của clip thử.
        tb = st.base_for(str(clip), "0.7")
        tb.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(self.src, f"{tb}.mp4")
        _ffmpeg("-f", "lavfi", "-i", "sine=frequency=300:duration=2", f"{tb}_vi_audio.wav")
        self.c.post("/chinhtruoc/luu", data={"id": self.mid, "zoom": "0", "chesub": "1", "y0": "100",
                                             "y1": "160", "gocdb": "-21", "ttsdb": "0"})
        m = sv._ct_muc(self.mid)
        self.assertEqual((m["loai"], m["y0"], m["y1"]), ("thu", 100, 160))
        self.assertEqual(self.c.get("/chinhtruoc/trangthai", params={"id": self.mid}).json()["long_tieng"], True)
        panel = self.c.get("/partials/chinhtruoc", params={"id": self.mid}).text
        self.assertIn('id="ctGiong"', panel)                     # có audio giọng đọc
        self.assertIsNone(re.search(r'id="ctGiongK"[^>]*disabled', panel))
        for url in re.findall(r'src="(/chinhtruoc/tep[^"]+)"', panel):
            self.assertEqual(self.c.get(url.replace("&amp;", "&"), headers={"Range": "bytes=0-9"}).status_code, 206)
        # Có hai bản (bản thử đã lồng tiếng + file nguồn) → hàng nút chọn bản; chọn "nguon" là
        # về video thật, không kèm giọng đọc.
        self.assertEqual([(b["key"], b["dang"]) for b in m["cac_ban"]],
                         [("clip", False), ("thu", True), ("nguon", False)])
        self.assertEqual(panel.count('class="small ct-ban'), 3)
        self.assertTrue(m["co_thu"])
        self.assertIn("🔁 Làm lại bản thử 3 phút 0.7x theo cài đặt mới", panel)   # đã có bản thử → nút thành "làm lại"
        self.assertEqual(sv._ct_muc(self.mid, "clip")["audio_url"], "")     # clip gốc: không kèm giọng
        m_nguon = sv._ct_muc(self.mid, "nguon")
        self.assertEqual((m_nguon["loai"], m_nguon["audio_url"]), ("nguon", ""))
        self.assertTrue(m_nguon["video_url"].startswith("/chinhtruoc/nguon?src="))
        p_nguon = self.c.get("/partials/chinhtruoc", params={"id": self.mid, "xem": "nguon"}).text
        self.assertIn("file nguồn gốc — video thật", p_nguon)
        # Lưu lúc đã có video ① của bản thử → ghi luôn _vungsub.json cạnh nó (trang 🫥 thấy cùng số).
        self.assertIn('"y0": 100', Path(f"{tb}_vungsub.json").read_text(encoding="utf-8"))
        # Tick thẳng HÀNG BẢN THỬ ở bảng cũng mở đúng video này và vẫn biết file nguồn.
        m2 = sv._ct_muc("base:" + tb.relative_to(self.out).as_posix())
        self.assertEqual((m2["khoa"], m2["src"]), ("tap moi", str(self.src)))
        # …và mặc định phát bản thử đã lồng tiếng, kể cả khi video ① cả bài cũng đã có giọng đọc
        # (khung chỉnh trước đi theo luồng 3 phút; video cả bài là bản xem thêm qua nút "Xem bản").
        that = st.base_for(str(self.src), "0.7")
        that.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(self.src, f"{that}.mp4")
        _ffmpeg("-f", "lavfi", "-i", "sine=frequency=200:duration=2", f"{that}_vi_audio.wav")
        self.assertEqual(sv._ct_muc("base:" + tb.relative_to(self.out).as_posix())["loai"], "thu")
        id_that = "base:" + that.relative_to(self.out).as_posix()
        self.assertEqual(sv._ct_muc(id_that)["loai"], "thu")
        self.assertEqual(sv._ct_muc(id_that, "that")["loai"], "that")
        self.assertEqual([b["key"] for b in sv._ct_muc(id_that)["cac_ban"]], ["clip", "thu", "that", "nguon"])
        for f in that.parent.glob(that.name + "*"):      # bỏ bản cả bài; thu3p/ trong cùng thư mục giữ lại
            f.unlink()
        # ④ của bản thử xong → <thu>_sub.mp4: khung mở BẢN ĐÃ DỰNG mặc định, không kèm giọng rời,
        # tắt mô phỏng (DA_DUNG), dấu ban_thu theo file mới hơn; vẫn chọn lại được bản ① + giọng.
        import os
        # 06/12/2026 (user): bản thử đã dựng mang tên riêng thu3p/BAN_THU_XONG_x0.7.mp4 (chay_doan
        # đổi tên từ <thu>_sub.mp4 sau ④ — doan.don_vao_done); tên cũ _sub.mp4 vẫn nhận.
        xong = tb.parent / st.doan.ten_thu_xong(tb)
        self.assertEqual(xong.name, "BAN_THU_XONG_x0.7.mp4")
        shutil.copy(self.src, f"{tb}_sub.mp4")
        self.assertEqual(st.doan.don_vao_done(tb), xong)
        self.assertFalse(Path(f"{tb}_sub.mp4").exists())
        t_dung = int(Path(f"{tb}_vi_audio.wav").stat().st_mtime) + 500
        os.utime(xong, (t_dung, t_dung))
        md = sv._ct_muc(self.mid)
        self.assertEqual((md["loai"], md["video"], md["audio"], md["ban_thu"]),
                         ("dung", xong, None, t_dung))
        self.assertEqual(sv._ban_thu_xong("Tap Moi"), xong)
        self.assertEqual([b["key"] for b in md["cac_ban"]], ["clip", "dung", "thu", "nguon"])
        self.assertEqual(md["base_do"], tb.relative_to(self.out).as_posix())   # dò trên video ①, không phải _sub
        pd = self.c.get("/partials/chinhtruoc", params={"id": self.mid}).text
        self.assertIn("const DA_DUNG = true;", pd)
        self.assertIn("ĐÃ DỰNG ④", pd)
        self.assertNotIn('id="ctGiong"', pd)
        self.assertIsNone(re.search(r'id="ctGiongK"[^>]*disabled', pd))     # thanh vẫn đổi số được
        self.assertIn("🔁 Làm lại bản thử 3 phút 0.7x theo cài đặt mới", pd)
        self.assertEqual(sv._ct_muc(self.mid, "thu")["loai"], "thu")
        self.assertIn("const DA_DUNG = false;", self.c.get("/partials/chinhtruoc", params={"id": self.mid, "xem": "thu"}).text)
        xong.unlink()
        self.assertEqual(sv._ct_muc(self.mid)["loai"], "thu")
        shutil.copy(self.src, f"{tb}_sub.mp4")                   # bản thử dựng kiểu cũ vẫn mở được
        self.assertEqual(sv._ct_muc(self.mid)["loai"], "dung")
        Path(f"{tb}_sub.mp4").unlink()
        # Chạy thử lại ghi đè file cùng tên → địa chỉ phát kèm dấu giờ sửa (khỏi dính bản cũ trong
        # bộ đệm trình duyệt), và dấu ban_thu đổi theo để khung biết đã có bản mới.
        import os
        self.assertRegex(m2["audio_url"], r"&v=\d+$")
        cu = sv._ct_muc(self.mid)["ban_thu"]
        os.utime(f"{tb}_vi_audio.wav", (cu + 50, cu + 50))
        moi = sv._ct_muc(self.mid)
        self.assertEqual(moi["ban_thu"], cu + 50)
        self.assertTrue(moi["audio_url"].endswith(f"&v={cu + 50}"))
        self.assertEqual(self.c.get("/chinhtruoc/trangthai", params={"id": self.mid}).json()["ban_thu"], cu + 50)
        # Trang 🫥 sửa / bỏ vùng thì kho chỉnh trước theo ngay (kẻo ④ lấy số cũ).
        rel = tb.relative_to(self.out).as_posix()
        self.assertTrue(self.c.post("/vungsub/luu", data={"base": rel, "y0": "90", "y1": "150"}).json()["ok"])
        self.assertEqual((ct.vung("tap moi")["y0"], ct.vung("tap moi")["y1"]), (90, 150))
        self.c.post("/vungsub/xoa", data={"base": rel})
        self.assertIsNone(ct.vung("tap moi"))

    def test_65_bang_moc_gio_co_nut_nghe_goc_va_nghe_giong(self):
        """⏱ Mốc giờ 5 câu đầu: mỗi câu nghe được TIẾNG GỐC (từ video ①, đúng khe sub) và GIỌNG
        ĐỌC phần mềm tạo (từ audio đã xếp, đúng chỗ câu đó nằm)."""
        import json
        b = self.out / "Bai Nghe" / "Bai Nghe_x0.7"
        b.parent.mkdir(parents=True)
        shutil.copy(self.src, f"{b}.mp4")
        _ffmpeg("-f", "lavfi", "-i", "sine=frequency=300:duration=3", f"{b}_vi_audio.wav")
        srt = "1\n00:00:00,500 --> 00:00:01,200\n{}\n\n2\n00:00:01,500 --> 00:00:02,400\n{}\n"
        Path(f"{b}.srt").write_text(srt.format("你好。", "走吧。"), encoding="utf-8")
        Path(f"{b}_vi.srt").write_text(srt.format("Xin chào.", "Đi thôi."), encoding="utf-8")
        Path(f"{b}_vi_timeline.json").write_text(json.dumps({"cues": [
            {"srt_start_ms": 500, "start_ms": 500, "duration_ms": 900},
            {"srt_start_ms": 1500, "start_ms": 1650, "duration_ms": 700}]}), encoding="utf-8")
        html = self.c.get("/partials/socau", params={"base": "Bai Nghe/Bai Nghe_x0.7"}).text
        self.assertEqual(html.count("▶ Nghe gốc"), 2 + 1)        # 2 nút + 1 lần trong dòng giải thích
        self.assertEqual(html.count("▶ Nghe giọng"), 2 + 1)
        self.assertRegex(html, r'data-loai="goc"\s+data-s="500" data-e="1200"')       # khe sub của câu 1
        self.assertRegex(html, r'data-loai="giong"\s+data-s="1650" data-e="2350"')   # chỗ giọng câu 2 nằm
        for url in re.findall(r'<audio id="sc\w+" src="([^"]+)"', html):
            self.assertEqual(self.c.get(url.replace("&amp;", "&"), headers={"Range": "bytes=0-9"}).status_code, 206)
        self.assertEqual(len(re.findall(r'<audio id="sc\w+"', html)), 2)
        # Mốc giờ thuộc bản nhận diện CŨ (_words.json 3 trường) → bảng cảnh báo + nút chạy lại cả
        # bài, ép nhận diện lại; bản mới (4 trường) thì không cảnh báo.
        self.assertNotIn("/chaylai", html)
        Path(f"{b}_words.json").write_text('[[0.5, 0.8, "你"], [0.8, 1.2, "好。"]]', encoding="utf-8")
        html = self.c.get("/partials/socau", params={"base": "Bai Nghe/Bai Nghe_x0.7"}).text
        self.assertIn("bản cũ", html)
        self.assertIn('hx-post="/chaylai"', html)
        nguon = self.tmp / "Bai Nghe.mp4"
        shutil.copy(self.src, nguon)
        self.c.post("/nguon/nap", data={"sources": str(nguon)})
        r = self.c.post("/chaylai", data={"base": "Bai Nghe/Bai Nghe_x0.7"}, headers={"hx-request": "true"})
        self.assertEqual((r.status_code, len(self.xep)), (200, 1))
        buoc = self.xep[0][1]
        self.assertEqual(len(buoc), 4)                           # ① ② ③ ④
        self.assertIn("--redo-asr", buoc[0].argv)                # bỏ mốc giờ cũ, nhận diện lại
        self.assertEqual(buoc[0].argv[3], str(nguon))
        Path(f"{b}_words.json").write_text('[[0.5, 0.8, "你", 0], [0.8, 1.2, "好。", 1]]', encoding="utf-8")
        self.assertNotIn("/chaylai", self.c.get("/partials/socau", params={"base": "Bai Nghe/Bai Nghe_x0.7"}).text)
        # Chưa có giọng (chỉ mới bước ①) → chỉ có nút nghe gốc.
        Path(f"{b}_vi_audio.wav").unlink()
        Path(f"{b}_vi_timeline.json").unlink()
        html = self.c.get("/partials/socau", params={"base": "Bai Nghe/Bai Nghe_x0.7"}).text
        self.assertIn('data-loai="goc"', html)
        self.assertNotIn('data-loai="giong"', html)
        shutil.rmtree(b.parent)

    # ── 🐢 tốc độ sau khi làm chậm: mỗi tốc độ một bản thử riêng ─────────────
    def test_6a_moi_toc_do_mot_ban_thu_rieng(self):
        """User yêu cầu 20/11/2026: tốc độ sau khi làm chậm cũng chỉnh thử được trên 3 phút đầu —
        thử 0.7 rồi thử 0.8, chọn lại 0.7 là CÓ SẴN bản đã làm (không xếp việc, không đụng file)."""
        import os
        clip = self.out / "Tap Moi" / "thu3p" / "Tap Moi_thu3p.mp4"   # 05/12/2026: trong thư mục video
        tb7, tb8 = st.base_for(str(clip), "0.7"), st.base_for(str(clip), "0.8")
        self.assertTrue(Path(f"{tb7}_vi_audio.wav").is_file())   # bản thử 0.7 do test_6 để lại
        m7 = sv._ct_muc(self.mid)
        self.assertEqual((m7["toc"], m7["loai"]), ("0.7", "thu"))
        self.assertEqual([(t["toc"], t["co_giong"], t["dang"]) for t in m7["cac_toc"]],
                         [("0.6", False, False), ("0.7", True, True), ("0.8", False, False),
                          ("0.9", False, False), ("1.0", False, False)])
        # Các nấc của hàng nút = đúng các nấc của ô "Tốc độ sau khi làm chậm" ở khối ①.
        o = re.search(r'(?s)<select name="speed">(.*?)</select>', self.c.get("/").text).group(1)
        self.assertEqual(tuple(re.findall(r'<option value="([^"]+)"', o)), ct.TOC_DO)

        # Chuyển sang 0.8 (chưa thử): xem clip gốc phát chậm 0.8x, nút là "chạy thử ở 0.8x" —
        # chỉ đổi tốc độ thì KHÔNG xếp việc gì.
        p8 = self.c.get("/partials/chinhtruoc", params={"id": self.mid, "toc": "0.8"}).text
        self.assertEqual(self.xep, [])
        self.assertRegex(p8, r'id="ctPanel" data-mid="src:[^"]+" data-toc="0\.8">')   # khung ghi tốc độ đang xem
        self.assertIn("🧪 Chạy thử 3 phút ở tốc độ 0.8x (nhận diện + dịch + lồng tiếng + dựng sub)", p8)
        self.assertIn("Tốc độ 0.8x chưa có bản thử", p8)
        self.assertIn("đang phát chậm 0.8x để xem thử nhịp", p8)
        self.assertRegex(p8, r'ct-toc primary" data-toc="0\.8"\s+data-nhan="0\.8x" disabled')
        self.assertRegex(p8, r'ct-toc ghost" data-toc="0\.7"[^>]*>0\.7x ✅ có sẵn<')
        self.assertIn('"ct_toc": "0.8"', p8.replace("&#34;", '"'))
        self.assertIsNone(re.search(r"<(input|select|textarea)[^>]*\sname=", p8))
        m8 = sv._ct_muc(self.mid, toc="0.8")
        self.assertEqual((m8["toc"], m8["loai"], m8["co_thu"], m8["ban_thu"]), ("0.8", "clip", False, 0))

        # 🧪 ở 0.8: chạy ĐÚNG tốc độ đó, mọi file ra mang tag _x0.8 — không đụng file bản 0.7.
        r = self.c.post("/chinhtruoc/thu", data={"ct_id": self.mid, "ct_toc": "0.8"}, headers={"hx-request": "true"})
        self.assertEqual((r.status_code, len(self.xep)), (200, 1))
        ten, buoc = self.xep[0]
        self.assertIn("×0.8 ", ten)
        a1 = buoc[0].argv
        self.assertEqual(a1[a1.index("--speed") + 1], "0.8")
        self.assertTrue(any(str(a).endswith("_thu3p_x0.8_vi.srt") for a in buoc[2].argv))
        self.assertFalse(any("_x0.7" in str(a) for b in buoc for a in b.argv))
        # Việc 0.8 đang chạy: khung đang xem 0.8 thấy tiến độ; khung đang xem 0.7 thì KHÔNG coi là
        # việc của mình (bản 0.7 vẫn xem bình thường) nhưng nút 0.8x hiện ⏳.
        viec = {"id": 1, "title": ten, "status": "running", "step_index": 0, "step_total": 3,
                "step_label": "① Chậm video + SRT tiếng Trung"}
        with patch.object(sv.q, "state", lambda: {"current": viec, "pending": [], "history": []}):
            t7 = self.c.get("/chinhtruoc/trangthai", params={"id": self.mid, "toc": "0.7"}).json()
            t8 = self.c.get("/chinhtruoc/trangthai", params={"id": self.mid, "toc": "0.8"}).json()
        self.assertEqual((t7["thu"]["dang"], t8["thu"]["dang"]), (False, True))
        self.assertEqual((t7["toc"], t8["toc"]), ("0.7", "0.8"))
        self.assertEqual([t["toc"] for t in t7["cac_toc"] if t["dang"]], ["0.8"])
        self.assertEqual([t["toc"] for t in t7["cac_toc"] if t["co_giong"]], ["0.7"])

        # Giả lập bản thử 0.8 chạy xong → khung 0.8 phát bản 0.8.
        shutil.copy(self.src, f"{tb8}.mp4")
        _ffmpeg("-f", "lavfi", "-i", "sine=frequency=500:duration=2", f"{tb8}_vi_audio.wav")
        m8 = sv._ct_muc(self.mid, toc="0.8")
        self.assertEqual((m8["loai"], m8["video"], m8["co_thu"]), ("thu", Path(f"{tb8}.mp4"), True))
        # CHỌN LẠI 0.7: bản đã làm có sẵn — không xếp việc, file bản 0.7 không bị đụng tới.
        self.xep.clear()
        dau = {p.name: p.stat().st_mtime_ns for p in tb7.parent.iterdir() if "_x0.7" in p.name}
        p7 = self.c.get("/partials/chinhtruoc", params={"id": self.mid, "toc": "0.7"}).text
        m7 = sv._ct_muc(self.mid, toc="0.7")
        self.assertEqual((m7["loai"], m7["video"], m7["audio"]),
                         ("thu", Path(f"{tb7}.mp4"), Path(f"{tb7}_vi_audio.wav")))
        self.assertEqual(self.xep, [])
        self.assertEqual({p.name: p.stat().st_mtime_ns for p in tb7.parent.iterdir() if "_x0.7" in p.name}, dau)
        self.assertIn("bản thử 3 phút đầu ở tốc độ 0.7x — video ① + giọng đọc rời (chưa dựng ④)", p7)
        self.assertIn("🔁 Làm lại bản thử 3 phút 0.7x theo cài đặt mới", p7)
        self.assertRegex(p7, r'ct-toc primary" data-toc="0\.7"\s+data-nhan="0\.7x" disabled')
        self.assertRegex(p7, r'ct-toc ghost" data-toc="0\.8"[^>]*>0\.8x ✅ có sẵn<')
        self.assertEqual([b["nhan"] for b in m7["cac_ban"] if b["key"] == "thu"], ["🧪 Bản thử 3 phút 0.7x video ① + giọng đọc rời"])
        # Mọi đoạn script của khung (hàng nút tốc độ + phần chính) đúng cú pháp, ở cả hai kiểu khung.
        if shutil.which("node"):
            for html in (p7, p8):
                ds = re.findall(r"<script>(.*?)</script>", html, re.S)
                self.assertEqual(len(ds), 2)
                for js in ds:
                    f = self.tmp / "khung.js"
                    f.write_text(js, encoding="utf-8")
                    kq = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
                    self.assertEqual(kq.returncode, 0, kq.stderr[:300])
        # Tick thẳng HÀNG của một bản thử ở bảng → khung mở ở tốc độ của chính hàng đó.
        for tb, toc in ((tb7, "0.7"), (tb8, "0.8")):
            self.assertEqual(sv._ct_muc("base:" + tb.relative_to(self.out).as_posix())["toc"], toc)
        # 💾 ghi tốc độ đang chọn vào khoá speed của khối ① (lượt chạy thật dùng đúng nó); khung
        # bản cũ không gửi toc thì speed giữ nguyên.
        luu = {"id": self.mid, "zoom": "0", "chesub": "1", "y0": "", "y1": "", "gocdb": "-21", "ttsdb": "0"}
        d = self.c.post("/chinhtruoc/luu", data={**luu, "toc": "0.8"}).json()
        self.assertEqual((d["speed"], sv.load_settings()["speed"]), ("0.8", "0.8"))
        self.assertEqual(sv._ct_muc(self.mid)["toc"], "0.8")     # hàng nguồn chờ: theo tốc độ khối ①
        self.assertNotIn("speed", self.c.post("/chinhtruoc/luu", data=luu).json())
        self.assertEqual(sv.load_settings()["speed"], "0.8")
        self.c.post("/chinhtruoc/luu", data={**luu, "toc": "0.7"})
        self.assertEqual(sv.load_settings()["speed"], "0.7")
        # ↔ Chiều rộng lớp che đã chỉnh ở khung: ghi cả vào _vungsub.json cạnh video ①; trang 🫥
        # (chỉ sửa chiều DỌC) bấm Lưu thì khoảng ngang được GIỮ, và trang vẽ dải đúng khoảng đó.
        rel = tb7.relative_to(self.out).as_posix()
        self.c.post("/chinhtruoc/luu", data={**luu, "y0": "100", "y1": "160", "x0": "60", "x1": "260", "toc": "0.7"})
        self.assertIn('"x0": 60', Path(f"{tb7}_vungsub.json").read_text(encoding="utf-8"))
        self.assertTrue(self.c.post("/vungsub/luu", data={"base": rel, "y0": "90", "y1": "150"}).json()["ok"])
        self.assertEqual(ct.vung("tap moi"), {"y0": 90, "y1": 150, "w": 320, "h": 180, "x0": 60, "x1": 260})
        self.assertIn('"x1": 260', Path(f"{tb7}_vungsub.json").read_text(encoding="utf-8"))
        self.assertIn("X0 = 60, X1 = 260", self.c.get("/vungsub", params={"base": rel}).text)
        self.c.post("/vungsub/xoa", data={"base": rel})
        self.assertIsNone(ct.vung("tap moi"))
        for p in tb8.parent.iterdir():                           # dọn bản 0.8 cho các bài sau
            if "_x0.8" in p.name:
                os.remove(p)

    def test_6b_chuan_toc(self):
        for vao, ra in (("0.7", "0.7"), ("1", "1.0"), (0.80, "0.8"), ("0,9", "0.9"), ("0.75", "0.75"),
                        ("abc", "?"), ("9", "?"), ("", "?"), (None, "?"), ("0.2", "?")):
            self.assertEqual(ct.chuan_toc(vao, "?"), ra, vao)
        self.assertEqual(sv._toc_cua("Tap Moi_thu3p_x0.8"), "0.8")
        self.assertEqual(sv._toc_cua("Tap Moi_x1"), "1.0")
        self.assertEqual(sv._toc_cua("Tap Moi"), "")

    def test_7_bo_nguon_cho(self):
        self.c.post("/nguon/nap", data={"sources": LINK})
        self.c.post("/nguon/bo", data={"src": LINK}, headers={"hx-request": "true"})
        self.assertNotIn(LINK, sv.load_settings().get("cho_chinh", []))


class ServerCuTests(unittest.TestCase):
    """Server chạy BẢN CODE CŨ (20/11/2026): trang .html luôn là bản mới còn code .py chỉ nạp lúc
    khởi động — lệch nhau thì khung 🎛 Chỉnh trước từng đứng im ở "⏳ Đang nạp video…" (script hỏng
    cú pháp vì thiếu biến). Giữ ba lớp chặn: băng cảnh báo trên trang, launcher tự bật lại server
    cũ, và khung không vỡ khi gặp server cũ."""

    @classmethod
    def setUpClass(cls):
        cls.c = TestClient(sv.app)
        cls.c.cookies.set(sv.COOKIE, sv.TOKEN)
        if str(REPO / "myvideo") not in sys.path:
            sys.path.insert(0, str(REPO / "myvideo"))
        import chay
        cls.chay = chay

    def test_trang_bao_khi_code_tren_dia_moi_hon_luc_khoi_dong(self):
        self.assertEqual(self.c.get("/api/ping").json(), {"app": "myvideo", "ma": sv.MA_KHOI_DONG})
        self.assertEqual(sv._code_cu(), "")
        self.assertNotIn("BẢN CODE CŨ", self.c.get("/amthanh").text)
        with patch.object(sv, "_ma_code", lambda: sv.MA_KHOI_DONG + 60):
            self.assertIn("code được sửa lúc", sv._code_cu())
            html = self.c.get("/amthanh").text
        self.assertIn("BẢN CODE CŨ", html)
        self.assertIn("đóng cửa sổ OmniVideo (launcher) rồi mở lại", html)
        # Server quá cũ chưa đăng ký hàm code_cu → trang (đã là bản mới) vẫn phải báo.
        ham = sv.templates.env.globals.pop("code_cu")
        try:
            self.assertIn("BẢN CODE CŨ", self.c.get("/amthanh").text)
        finally:
            sv.templates.env.globals["code_cu"] = ham

    def test_launcher_va_server_tinh_cung_mot_con_dau(self):
        self.assertEqual(self.chay._ma_code(), sv._ma_code())

    def test_khung_khong_vo_khi_server_cu_thieu_truong_moi(self):
        """Dựng khung với bộ dữ liệu của server CŨ (thiếu ban_thu, cac_ban, co_thu, du_phong_url,
        zoom_y) — script vẫn phải đúng cú pháp."""
        m_cu = {"id": "base:a/a_x0.7", "khoa": "a", "ten": "a_x0.7", "src": "C:/a.mp4", "loai": "that",
                "video_url": "/chinhtruoc/tep?f=a/a_x0.7.mp4", "audio_url": "", "base_do": "a/a_x0.7",
                "w": 320, "h": 180, "ly_do": "", "co_vung": False, "y0": 130, "y1": 158}
        html = sv.templates.env.get_template("_chinhtruoc.html").render(
            m=m_cu, mid=m_cu["id"], zoom=0, chesub=True, gocdb=-21, ttsdb=0, thu_phut=3)
        js = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
        self.assertIn("const BAN_THU = 0;", js)
        self.assertNotRegex(js, r"const \w+ = ;")
        if shutil.which("node"):
            with tempfile.TemporaryDirectory() as tmp:
                f = Path(tmp) / "khung.js"
                f.write_text(js, encoding="utf-8")
                kq = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
                self.assertEqual(kq.returncode, 0, kq.stderr[:300])

    def test_launcher_nhan_ra_server_cu_va_tat_duoc_no(self):
        """Server giả trả /api/ping: thiếu "ma" hoặc "ma" cũ hơn đĩa = cũ; "ma" bằng đĩa = mới. Tắt
        theo cổng: tìm đúng PID đang nghe, tắt xong cổng trống."""
        import json
        import socket
        import time
        with socket.socket() as so:
            so.bind(("127.0.0.1", 0))
            port = so.getsockname()[1]
        ma = self.chay._ma_code()
        ma_chay = Path(tempfile.gettempdir()) / f"ping_gia_{port}.py"
        ma_chay.write_text(
            "import json, sys\n"
            "from http.server import BaseHTTPRequestHandler, HTTPServer\n"
            "tra = json.loads(sys.argv[2])\n"
            "class H(BaseHTTPRequestHandler):\n"
            "    def do_GET(self):\n"
            "        b = json.dumps(tra).encode(); self.send_response(200)\n"
            "        self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(b)\n"
            "    def log_message(self, *a): pass\n"
            "HTTPServer(('127.0.0.1', int(sys.argv[1])), H).serve_forever()\n", encoding="utf-8")

        def bat(tra):
            p = subprocess.Popen([sys.executable, str(ma_chay), str(port), json.dumps(tra)])
            for _ in range(50):
                if not self.chay._cong_trong(port):
                    break
                time.sleep(0.1)
            return p

        try:
            for tra, cu in (({"app": "myvideo"}, True), ({"app": "myvideo", "ma": ma - 5}, True),
                            ({"app": "myvideo", "ma": ma}, False), ({"app": "khac"}, False)):
                p = bat(tra)
                try:
                    self.assertEqual(self.chay._server_cu(port), cu, tra)
                    # python của venv trên Windows là tiến trình bọc: cái thật sự nghe cổng là
                    # tiến trình CON của nó → chỉ đòi tìm ra MỘT pid, tắt xong thì cả hai cùng hết.
                    self.assertIsInstance(self.chay._pid_nghe_cong(port), int)
                finally:
                    self.assertTrue(self.chay._tat_server_o_cong(port))     # tắt theo cổng
                    self.assertTrue(self.chay._cong_trong(port))
                    p.wait(timeout=5)
            self.assertFalse(self.chay._server_cu(port))            # không ai nghe → không coi là cũ
            self.assertIsNone(self.chay._pid_nghe_cong(port))
            self.assertFalse(self.chay._tat_server_o_cong(port))
        finally:
            ma_chay.unlink()


class ViTriDocTests(unittest.TestCase):
    """↕ Vị trí dọc sau khi phóng (bước ④ --zoom-y): dựng THẬT bằng ffmpeg trên một khung nửa
    trên ĐỎ, nửa dưới XANH rồi đo màu — chắc chiều kéo đúng như nhãn trên trang."""

    @classmethod
    def setUpClass(cls):
        if str(REPO / "myvideo") not in sys.path:
            sys.path.insert(0, str(REPO / "myvideo"))
        import video_gansub_cung
        cls.vg = video_gansub_cung

    def _mau(self, zoom, zoom_y):
        """→ (tỉ lệ đỏ, cỡ khung ra) sau khi áp filter phóng."""
        r = subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x32", "-f", "lavfi", "-i",
             "color=blue:s=64x32", "-filter_complex",
             f"[0][1]vstack,{self.vg.loc_zoom(zoom, zoom_y, 64, 64)}", "-frames:v", "1",
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
        self.assertEqual(len(r), 64 * 64 * 3)                    # khung ra vẫn 64×64
        do = sum(1 for i in range(0, len(r), 3) if r[i] > 128 and r[i + 2] < 128)
        return do / (64 * 64)

    def test_keo_len_xuong_dung_chieu(self):
        self.assertAlmostEqual(self._mau(100, 0), 0.5, delta=0.06)      # giữa: nửa đỏ nửa xanh
        self.assertLess(self._mau(100, 100), 0.03)       # +100 = hình dịch LÊN hết cỡ → chỉ còn nửa dưới (xanh)
        self.assertGreater(self._mau(100, -100), 0.97)   # −100 = hình dịch XUỐNG hết cỡ → chỉ còn nửa trên (đỏ)
        self.assertAlmostEqual(self._mau(100, -50), 0.75, delta=0.06)

    def test_phong_to_cat_ve_dung_khung_cu(self):
        """User báo 24/11/2026: video 854×480 phóng 10% ra 852×478, không còn đúng tỉ lệ gốc — phép
        tính số thực của ffmpeg làm hụt khung (528/1.1 = 479,99999… → 478). Giờ chuỗi filter mang
        SỐ CỤ THỂ: phóng lên cỡ chẵn ≥ khung gốc rồi crop ĐÚNG khung gốc, mức nào cũng vậy."""
        self.assertEqual(self.vg.loc_zoom(10, 0, 854, 480),
                         "scale=940:528:flags=lanczos,crop=854:480:43:24")
        self.assertEqual(self.vg.loc_zoom(10, 90, 854, 480, "3844/3843"),      # dịch lên 90% phần dôi (48px)
                         "scale=940:528:flags=lanczos,crop=854:480:43:46,setsar=sar=3844/3843:max=3844")
        for w, h in ((854, 480), (852, 480), (1920, 1080), (1280, 720), (640, 360), (720, 1280), (1080, 1920)):
            for zoom in range(1, 101):
                for zoom_y in (-100, 0, 100):
                    loc = self.vg.loc_zoom(zoom, zoom_y, w, h)
                    sw, sh, cw, ch, x, y = (int(n) for n in re.fullmatch(
                        r"scale=(\d+):(\d+):flags=lanczos,crop=(\d+):(\d+):(\d+):(\d+)", loc).groups())
                    self.assertEqual((cw, ch), (w, h), loc)                    # ra đúng khung gốc
                    self.assertTrue(sw >= w and sh >= h and sw % 2 == 0 and sh % 2 == 0, loc)
                    self.assertTrue(0 <= x <= sw - w and 0 <= y <= sh - h, loc)   # cửa sổ cắt nằm trong hình phóng
                    self.assertEqual(y, {-100: 0, 0: (sh - h) // 2, 100: sh - h}[zoom_y], loc)
        self.assertEqual(self.vg.loc_zoom(10, 0, 853, 481), self.vg.loc_zoom(10, 0, 852, 480))   # cạnh lẻ → chẵn
        with self.assertRaises(ValueError):
            self.vg.loc_zoom(10)                                 # thiếu cỡ khung: báo ngay, đừng đoán

    def test_buoc_4_giu_dung_khung_va_tieng_goc(self):
        """Chạy THẬT video_gansub_cung.py trên video 854×480 (SAR 3844:3843 như file Bilibili của
        user): phóng 10% + dịch lên 90% + thay tiếng + giữ tiếng gốc −14 dB → video ra vẫn 854×480,
        cùng SAR, và tiếng ra có CẢ giọng đọc (1000 Hz) lẫn tiếng gốc (440 Hz). Bỏ --goc-db thì tiếng
        gốc tắt hẳn như cũ."""
        import os
        import numpy as np

        def muc(tep):
            """→ (mức 440 Hz, mức 1000 Hz) của tiếng trong video, 0…1 so với đỉnh phổ."""
            pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(tep), "-vn", "-ac", "1", "-ar", "8000",
                                  "-f", "s16le", "-"], capture_output=True, check=True).stdout
            pho = np.abs(np.fft.rfft(np.frombuffer(pcm, dtype=np.int16).astype(np.float64)))
            tan = np.fft.rfftfreq(len(pcm) // 2, 1 / 8000)
            lay = lambda f: float(pho[(tan > f - 15) & (tan < f + 15)].max() / pho.max())  # noqa: E731
            return lay(440), lay(1000)

        with tempfile.TemporaryDirectory() as tmp:
            video, giong = Path(tmp) / "khung_x0.7.mp4", Path(tmp) / "giong.wav"
            _ffmpeg("-f", "lavfi", "-i", "testsrc=size=854x480:rate=10", "-f", "lavfi", "-i", "sine=frequency=440",
                    "-t", "2", "-vf", "setsar=sar=3844/3843:max=3844", "-pix_fmt", "yuv420p", "-c:v", "libx264",
                    "-c:a", "aac", str(video))
            _ffmpeg("-f", "lavfi", "-i", "sine=frequency=1000:duration=2", str(giong))
            ra = Path(tmp) / "khung_x0.7_sub.mp4"

            def dung(*them):
                kq = subprocess.run([sys.executable, str(REPO / "myvideo" / "video_gansub_cung.py"), str(video),
                                     "--audio", str(giong), "--zoom", "10", "--zoom-y=90", "--cpu", *them],
                                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                                    cwd=str(REPO), env={**os.environ, "PYTHONIOENCODING": "utf-8"})
                self.assertEqual(kq.returncode, 0, (kq.stdout + kq.stderr)[-400:])
                return kq.stdout

            ra_chu = dung("--goc-db", "-14")
            self.assertIn("hình dịch LÊN 90% phần dôi", ra_chu)
            self.assertIn("Giữ tiếng gốc dưới giọng đọc: -14dB", ra_chu)
            khung = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                    "stream=width,height,sample_aspect_ratio", "-of", "csv=p=0", str(ra)],
                                   capture_output=True, text=True).stdout.strip()
            self.assertEqual(khung, "854,480,3844:3843")          # đúng cỡ + tỉ lệ của video gốc
            goc, doc = muc(ra)
            self.assertGreater(doc, 0.9)                          # giọng đọc là tiếng chính
            self.assertAlmostEqual(goc, 10 ** (-14 / 20), delta=0.08)   # tiếng gốc còn, nhỏ hơn 14 dB
            dung()                                                # không --goc-db: thay tiếng = tắt hẳn tiếng gốc
            self.assertLess(muc(ra)[0], 0.01)


class CheNgangTests(unittest.TestCase):
    """↔ Chiều rộng lớp che mờ (bước ④ --vung y0:y1:x0:x1): dựng THẬT bằng ffmpeg trên một khung kẻ
    ca-rô mịn rồi so với khung gốc — trong vùng che phải nhoè, NGOÀI vùng che không đổi pixel nào."""

    W, H = 320, 180
    CARO = "nullsrc=s=320x180,geq=lum='255*mod(floor(X/4)+floor(Y/4),2)':cb=128:cr=128,format=yuv420p"

    @classmethod
    def setUpClass(cls):
        if str(REPO / "myvideo") not in sys.path:
            sys.path.insert(0, str(REPO / "myvideo"))
        import video_gansub_cung
        cls.vg = video_gansub_cung

    def _khung(self, loc=""):
        r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", self.CARO + (f",{loc}" if loc else ""),
                            "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                           capture_output=True, check=True).stdout
        self.assertEqual(len(r), self.W * self.H)
        return r

    def _lech(self, a, b, x0, x1, y0, y1):
        """Độ lệch trung bình (0–255) giữa hai khung trong ô [x0,x1)×[y0,y1)."""
        tong = sum(abs(a[y * self.W + x] - b[y * self.W + x]) for y in range(y0, y1) for x in range(x0, x1))
        return tong / ((x1 - x0) * (y1 - y0))

    def test_chi_mo_dung_khoang_ngang(self):
        goc = self._khung()
        hep = self._khung(self.vg.loc_che({"y0": 120, "y1": 160, "x0": 80, "x1": 240}))
        self.assertGreater(self._lech(goc, hep, 90, 230, 125, 155), 60)       # trong vùng: ca-rô nhoè thành xám
        self.assertEqual(self._lech(goc, hep, 0, 80, 120, 160), 0)            # bên TRÁI vùng che: nguyên nét
        self.assertEqual(self._lech(goc, hep, 240, 320, 120, 160), 0)         # bên PHẢI vùng che: nguyên nét
        self.assertEqual(self._lech(goc, hep, 0, 320, 0, 120), 0)             # phía trên dải
        self.assertEqual(self._lech(goc, hep, 0, 320, 160, 180), 0)           # phía dưới dải
        # Không ghi x0/x1 = phủ hết bề ngang như trước giờ: hai đầu dải cũng nhoè.
        het = self._khung(self.vg.loc_che({"y0": 120, "y1": 160}))
        self.assertGreater(self._lech(goc, het, 4, 76, 125, 155), 60)
        self.assertGreater(self._lech(goc, het, 244, 316, 125, 155), 60)

    def test_chuoi_filter_cu_khong_doi_va_canh_le_lam_tron_chan(self):
        self.assertEqual(self.vg.loc_che({"y0": 10, "y1": 50}),
                         "split[goc][mo];[mo]crop=iw:40:0:10,gblur=sigma=10[dai];[goc][dai]overlay=0:10")
        self.assertEqual(self.vg.loc_che({"y0": 10, "y1": 50, "x0": 81, "x1": 241}, ":enable='between(t,1,2)'"),
                         "split[goc][mo];[mo]crop=160:40:80:10,gblur=sigma=10[dai];"
                         "[goc][dai]overlay=80:10:enable='between(t,1,2)'")

    def test_chay_ca_lenh_buoc_4_tren_video_ca_ro(self):
        """Chạy THẬT video_gansub_cung.py (không sub, không thay tiếng, encode CPU) trên một video
        ca-rô đứng yên với --vung y0:y1:x0:x1 rồi đo khung hình ra: trong khoảng ngang đã chọn mất
        hết nét ca-rô, hai bên và phía trên còn nguyên nét."""
        import os
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "caro_x0.7.mp4"
            _ffmpeg("-f", "lavfi", "-i", self.CARO + ",fps=10", "-t", "2", "-c:v", "libx264", "-crf", "10", str(video))
            kq = subprocess.run([sys.executable, str(REPO / "myvideo" / "video_gansub_cung.py"), str(video),
                                 "--vung", "120:160:80:240", "--che-khe", "0", "--cpu"],
                                capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO),
                                env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            ra = Path(tmp) / "caro_x0.7_sub.mp4"
            self.assertEqual(kq.returncode, 0, (kq.stdout + kq.stderr)[-400:])
            self.assertIn("ngang x 80–240 / 320px", kq.stdout)
            self.assertTrue(ra.is_file())
            a = subprocess.run(["ffmpeg", "-v", "error", "-i", str(ra), "-frames:v", "1", "-f", "rawvideo",
                                "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
        self.assertEqual(len(a), self.W * self.H)

        def net(x0, x1, y0, y1):          # chênh lệch trung bình giữa hai điểm ảnh kề nhau theo chiều ngang
            return sum(abs(a[y * self.W + x] - a[y * self.W + x + 1])
                       for y in range(y0, y1) for x in range(x0, x1 - 1)) / ((x1 - x0 - 1) * (y1 - y0))
        self.assertLess(net(90, 230, 125, 155), 8)        # trong lớp che: ca-rô nhoè hết
        self.assertGreater(net(4, 76, 125, 155), 30)      # bên trái lớp che: còn nét
        self.assertGreater(net(244, 316, 125, 155), 30)   # bên phải lớp che: còn nét
        self.assertGreater(net(90, 230, 40, 100), 30)     # phía trên dải: còn nét

    def test_doc_co_vung(self):
        d = self.vg.doc_vung
        self.assertEqual(d("120:160", 320, 180), {"y0": 120, "y1": 160, "w": 320, "h": 180})
        self.assertEqual(d("120:160:80:240", 320, 180), {"y0": 120, "y1": 160, "w": 320, "h": 180, "x0": 80, "x1": 240})
        self.assertEqual(d("120:160:0:320", 320, 180), {"y0": 120, "y1": 160, "w": 320, "h": 180})    # phủ hết → như cũ
        self.assertEqual(d("120:160:-5:999", 320, 180), {"y0": 120, "y1": 160, "w": 320, "h": 180})  # kẹp vào khung
        for sai in ("120", "1:2:3", "120:160:200:200", "a:b"):
            with self.assertRaises(ValueError):
                d(sai, 320, 180)


class KhoTests(unittest.TestCase):
    def test_vitri_chu_rieng_video_song_chung_ban_ghi_voi_dai_che(self):
        """↕ Vị trí chữ (03/12/2026) lưu cùng bản ghi với dải che: lưu/bỏ dải không làm mất
        số vị trí, lưu/bỏ vị trí không đụng dải."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp, patch.object(ct, "KHO_FILE", Path(tmp) / "k.json"):
            self.assertIsNone(ct.vitri("tap moi"))
            self.assertEqual(ct.luu_vitri("Tap Moi", "35"), 35)              # khoá viết thường
            self.assertEqual(ct.vitri("tap moi"), 35)
            self.assertIsNone(ct.vung("tap moi"))                            # chỉ có vitri → chưa có dải
            v = ct.luu_vung("tap moi", 120, 170, 320, 180)
            self.assertEqual(ct.vitri("tap moi"), 35)                        # lưu dải giữ vitri
            self.assertEqual(v, {"y0": 120, "y1": 170, "w": 320, "h": 180})   # dải trả về không lẫn vitri
            self.assertEqual(ct.vung("tap moi"), v)
            ct.bo_vung("tap moi")
            self.assertIsNone(ct.vung("tap moi"))
            self.assertEqual(ct.vitri("tap moi"), 35)                        # bỏ dải giữ vitri
            ct.luu_vung("tap moi", 100, 160, 320, 180)
            self.assertIsNone(ct.luu_vitri("tap moi", ""))                   # rỗng = về tự đặt
            self.assertIsNone(ct.vitri("tap moi"))
            self.assertEqual(ct.vung("tap moi")["y1"], 160)                  # bỏ vitri giữ dải
            ct.bo_vung("tap moi")
            self.assertEqual(ct._doc(), {})                                   # hết cả hai → xoá bản ghi
        self.assertEqual(ct.doc_vitri("12,6"), 13)
        self.assertEqual(ct.doc_vitri(0), 0)
        self.assertEqual(ct.doc_vitri("100"), 100)
        for xau in ("", None, "abc", "101", "-1"):
            self.assertIsNone(ct.doc_vitri(xau), xau)

    def test_ngang_cua_vung_che(self):
        self.assertIsNone(ct.ngang(None))
        self.assertIsNone(ct.ngang({"y0": 1, "y1": 9, "w": 320, "h": 180}))                       # bản ghi cũ
        self.assertIsNone(ct.ngang({"y0": 1, "y1": 9, "w": 320, "h": 180, "x0": 0, "x1": 320}))   # phủ hết
        self.assertEqual(ct.ngang({"y0": 1, "y1": 9, "w": 320, "h": 180, "x0": 40, "x1": 320}), (40, 320))
        self.assertIsNone(ct.ngang({"y0": 1, "y1": 9, "w": 320, "h": 180, "x0": 90, "x1": 90}))

    def test_gop_nguon_cho_moi_len_dau_bo_trung(self):
        self.assertEqual(ct.gop_nguon_cho(["a", "b"], ["c", "a"]), ["c", "a", "b"])
        self.assertEqual(len(ct.gop_nguon_cho([str(i) for i in range(100)], ["x"])), ct.CHO_MAX)

    def test_clip_3_phut_cat_mot_lan_va_cat_lai_khi_nguon_doi(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            src, clip = Path(tmp) / "a.mp4", Path(tmp) / "out" / "a_thu3p.mp4"
            _ffmpeg("-f", "lavfi", "-i", "testsrc=size=160x90:rate=10", "-f", "lavfi", "-i", "sine=frequency=440",
                    "-t", "2", "-pix_fmt", "yuv420p", str(src))
            self.assertFalse(ct.clip_con_dung(src, clip))
            self.assertTrue(ct.cat_clip(src, clip))                 # tự tạo thư mục, cắt bằng -c copy
            self.assertTrue(ct.clip_con_dung(src, clip))
            self.assertEqual(list(clip.parent.glob("*.tam.mp4")), [])
            t = clip.stat().st_mtime
            os.utime(src, (t + 100, t + 100))                       # file nguồn đổi → clip cũ hết dùng được
            self.assertFalse(ct.clip_con_dung(src, clip))
            hong = Path(tmp) / "hong.mp4"
            hong.write_bytes(b"khong phai video")
            self.assertFalse(ct.cat_clip(hong, Path(tmp) / "out" / "hong_thu3p.mp4"))   # không cắt được → False
            self.assertFalse((Path(tmp) / "out" / "hong_thu3p.mp4").exists())

    def test_doc_db(self):
        self.assertEqual(ct.doc_db("12", -20, 20, 0), 12)
        self.assertEqual(ct.doc_db("99", -20, 20, 0), 20)
        self.assertEqual(ct.doc_db("", -20, 20, -21), -21)
        self.assertEqual(ct.doc_db("-3,5", -20, 20, 0), -3)


if __name__ == "__main__":
    unittest.main()
