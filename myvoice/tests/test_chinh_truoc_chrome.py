# -*- coding: utf-8 -*-
"""🎛 CHỈNH TRƯỚC chạy trong CHROME THẬT (Playwright, 03/12/2026) — những thứ TestClient
không thấy được: script của khung có thật sự tác động lên hình sau khi khung NẠP LẠI.

Lỗi đã gặp: htmx 2 "settle" — sau swap, phần tử mới có cùng id với phần tử cũ bị chép lại
class/style của bản cũ rồi 20 ms sau mới trả về, xoá sạch những gì script vừa đặt (dải che,
phóng, tắt "⏳ Đang nạp"). Lần nạp ĐẦU không có phần tử cũ nên không lộ; từ lần hai (đổi bản
xem, đổi tốc độ, sau 🧪) hiệu ứng mất hết. base.html tắt attributesToSettle — test này giữ.

Server uvicorn thật trên cổng rảnh, cài đặt / kho / output trỏ thư mục tạm. Không có
Playwright hoặc Chrome thì bỏ qua."""
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
with patch.object(threading.Thread, "start", lambda self: None):     # không bật luồng nền
    from myvideo.web import chinhtruoc as ct, server as sv, steps as st

try:
    import uvicorn
    from playwright.sync_api import sync_playwright
except ImportError:                                                   # pragma: no cover
    uvicorn = sync_playwright = None


def _ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


@unittest.skipIf(sync_playwright is None or uvicorn is None, "cần playwright + uvicorn")
class ChinhTruocChromeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="ctchrome_"))
        cls.out = cls.tmp / "output"
        cls.out.mkdir()
        (cls.tmp / "web_settings.json").write_text("{}", encoding="utf-8")
        cls._va = [patch.object(sv, "SETTINGS_FILE", cls.tmp / "web_settings.json"),
                   patch.object(sv, "OUTPUT_DIR", cls.out), patch.object(st, "OUTPUT_DIR", cls.out),
                   patch.object(ct, "KHO_FILE", cls.tmp / "chinh_truoc.json"),
                   patch.object(ct, "XEM_DIR", cls.tmp / "xemtruoc")]
        for p in cls._va:
            p.start()
        cls.src = cls.tmp / "Tap Moi.mp4"
        # Nguồn nằm trong danh sách chờ (như sau ➕ Thêm vào danh sách) → hàng "src:" ở bảng
        # biết file gốc; ▶ Chạy mới dựng được việc ①②③④.
        (cls.tmp / "web_settings.json").write_text(json.dumps({"cho_chinh": [str(cls.src)]}), encoding="utf-8")
        _ffmpeg("-f", "lavfi", "-i", "testsrc=size=640x360:rate=10", "-f", "lavfi", "-i",
                "sine=frequency=440", "-t", "3", "-pix_fmt", "yuv420p", "-c:v", "libx264",
                "-c:a", "aac", str(cls.src))
        # Bản thử ①②③④ đã xong ở 0.7x: video ① + giọng rời + bản dựng _sub.mp4.
        tb = st.base_for(str(cls.out / f"Tap Moi{ct.THU_DUOI}.mp4"), "0.7")
        tb.parent.mkdir(parents=True)
        shutil.copy(cls.src, f"{tb}.mp4")
        shutil.copy(cls.src, f"{tb}_sub.mp4")
        _ffmpeg("-f", "lavfi", "-i", "sine=frequency=300:duration=2", f"{tb}_vi_audio.wav")
        with socket.socket() as sk:
            sk.bind(("127.0.0.1", 0))
            cls.port = sk.getsockname()[1]
        cls.server = uvicorn.Server(uvicorn.Config(sv.app, host="127.0.0.1", port=cls.port, log_level="warning"))
        threading.Thread(target=cls.server.run, daemon=True).start()
        for _ in range(100):
            try:
                with socket.create_connection(("127.0.0.1", cls.port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.1)
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch(channel="chrome")
        except Exception as e:                                        # pragma: no cover
            cls.pw.stop()
            cls.server.should_exit = True
            raise unittest.SkipTest(f"không mở được Chrome: {e}")

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.pw.stop()
        finally:
            cls.server.should_exit = True
            for p in cls._va:
                p.stop()
            shutil.rmtree(cls.tmp, ignore_errors=True)

    def _trang(self):
        ctx = self.browser.new_context(viewport={"width": 2048, "height": 730})
        ctx.add_cookies([{"name": sv.COOKIE, "value": sv.TOKEN, "url": f"http://127.0.0.1:{self.port}"}])
        pg = ctx.new_page()
        self.loi = []
        pg.on("pageerror", lambda e: self.loi.append(str(e)))
        pg.on("console", lambda m: self.loi.append(m.text) if m.type == "error" else None)
        pg.goto(f"http://127.0.0.1:{self.port}/", wait_until="load")
        return pg

    def _mo(self, pg, xem):
        pg.evaluate(f"window.moChinhTruoc({json.dumps('src:' + str(self.src))}, {json.dumps(xem)}, '0.7')")
        pg.wait_for_function(f"() => document.getElementById('ctPanel') && "
                             f"document.getElementById('ctLoai').textContent.includes({json.dumps(self.NHAN[xem])})",
                             timeout=20000)
        pg.wait_for_selector("#ctCho.an", timeout=20000, state="attached")   # video đã nạp
        pg.wait_for_timeout(200)                                            # qua mốc settle 20 ms của htmx

    NHAN = {"clip": "clip gốc 3 phút", "thu": "video ① + giọng đọc rời", "": "ĐÃ DỰNG ④"}

    def _do(self, pg):
        return pg.evaluate("""() => {
          const vis = id => getComputedStyle(document.getElementById(id)).display !== 'none';
          const che = document.getElementById('ctChe').getBoundingClientRect();
          return {che: vis('ctChe'), sub: vis('ctSub'), cheCao: che.height,
                  zoom: document.getElementById('ctZoom').style.transform,
                  cot: getComputedStyle(document.querySelector('.ct-luoi')).gridTemplateColumns.split(' ').length};
        }""")

    def test_nap_lai_khung_van_con_hieu_ung_va_ban_dung_tat_mo_phong(self):
        pg = self._trang()
        # Lần 1: clip gốc — dải che có chiều cao, phóng 20% áp lên lớp phóng, 3 cột ở màn rộng.
        self._mo(pg, "clip")
        pg.locator("#ctZoomK").evaluate("el => { el.value = 20; el.dispatchEvent(new Event('input', {bubbles: true})); }")
        d1 = self._do(pg)
        self.assertEqual((d1["che"], d1["sub"], d1["cot"]), (True, True, 3))
        self.assertGreater(d1["cheCao"], 5)
        self.assertIn("scale(1.2)", d1["zoom"])
        # Lần 2 (nạp lại khung): bản ① + giọng rời — dải che vẫn được đặt chỗ, lớp phóng vẫn
        # có transform, "⏳ Đang nạp" đã tắt (trước đây settle của htmx xoá sạch cả ba).
        self._mo(pg, "thu")
        d2 = self._do(pg)
        self.assertEqual((d2["che"], d2["sub"]), (True, True))
        self.assertGreater(d2["cheCao"], 5)
        self.assertIn("scale(1)", d2["zoom"])
        self.assertTrue(pg.locator("#ctGiong").count() == 1)
        # Lần 3: bản ĐÃ DỰNG ④ — tắt mô phỏng: không lớp mờ, không chữ mẫu, không phóng CSS,
        # không giọng rời; thanh giọng đọc vẫn kéo được (chỉ đổi số).
        self._mo(pg, "")
        d3 = self._do(pg)
        self.assertEqual((d3["che"], d3["sub"], d3["zoom"]), (False, False, ""))
        self.assertEqual(pg.locator("#ctGiong").count(), 0)
        self.assertFalse(pg.locator("#ctGiongK").is_disabled())
        self.assertIn("ĐÃ DỰNG ④", pg.locator(".ct-ban.primary").text_content())
        self.assertEqual(self.loi, [])
        pg.context.close()

    def test_tick_hang_thi_nut_xem_ban_thu_sang_va_mo_duoc(self):
        """▶ Xem bản thử ở thanh trên bảng: mờ khi chưa tick; tick hàng có bản thử đã dựng ④ →
        sáng; bấm → server mở file bằng trình phát (os.startfile)."""
        pg = self._trang()
        pg.wait_for_selector("#nutXemThu", timeout=20000)
        self.assertTrue(pg.locator("#nutXemThu").is_disabled())
        self.assertTrue(pg.locator("#nutChay").is_disabled())          # ▶ Chạy cũng mờ khi chưa tick
        o = pg.locator("#bang input.tickv[data-thu='xong']").first
        o.check()
        pg.wait_for_function("() => !document.getElementById('nutXemThu').disabled", timeout=5000)
        # ▶ Chạy (04/12/2026): tick → sáng; bấm → server xếp một việc ①②③④ cho video đó.
        self.assertFalse(pg.locator("#nutChay").is_disabled())
        xep = []
        with patch.object(sv.q, "enqueue", lambda title, steps, **k: xep.append(title)):
            pg.click("#nutChay")
            for _ in range(50):
                if xep:
                    break
                pg.wait_for_timeout(100)
        self.assertEqual(len(xep), 1)
        self.assertIn("Tap Moi_x0.7 — ▶ ①②③④", xep[0])
        mo = []
        with patch.object(sv.os, "startfile", lambda p: mo.append(Path(p))):
            pg.click("#nutXemThu")
            for _ in range(50):                                   # server gọi startfile trong vài trăm ms
                if mo:
                    break
                pg.wait_for_timeout(100)
        self.assertEqual([p.name for p in mo], [f"Tap Moi{ct.THU_DUOI}_x0.7_sub.mp4"])
        # Bảng vẽ lại (5 giây/lần) vẫn giữ tick và nút vẫn sáng.
        pg.evaluate("() => htmx.ajax('GET', '/partials/bang', {target: '#bang', swap: 'innerHTML'})")
        pg.wait_for_timeout(600)
        self.assertTrue(pg.locator("#bang input.tickv[data-thu='xong']").first.is_checked())
        self.assertFalse(pg.locator("#nutXemThu").is_disabled())
        self.assertEqual(self.loi, [])
        pg.context.close()

    def _doi_cuon_xong(self, pg):
        """Trang cuộn MƯỢT khung vào tầm nhìn — đo toạ độ lúc còn cuộn thì chuột rơi lệch."""
        truoc = None
        pg.wait_for_timeout(300)                      # cuộn mượt có thể chưa kịp bắt đầu
        for _ in range(30):
            pg.wait_for_timeout(150)
            y = pg.evaluate("() => window.scrollY")
            if y == truoc:
                return
            truoc = y

    def test_logo_kenh_keo_tha_va_to_nho_tren_hinh(self):
        """🏷 Logo kênh (07/12/2026, user: "phần Chỉnh trước có thể kéo thả logo và to nhỏ kích cỡ
        logo kênh"): lớp logo hiện ở góc phải trên đúng cỡ mặc định; kéo thân → dời, kéo góc
        dưới-phải → đổi bề rộng (giữ tỉ lệ PNG); 💾 ghi % khung vào bản riêng; ↺ về mặc định."""
        from PIL import Image
        kenh_dir = self.tmp / "kenh"
        (kenh_dir / "thu").mkdir(parents=True, exist_ok=True)
        Image.new("RGBA", (200, 100), (255, 0, 0, 255)).save(kenh_dir / "thu" / "logo.png")
        with patch.object(sv.kh, "KENH_DIR", kenh_dir), patch.object(sv.kh, "SETTINGS_FILE", sv.SETTINGS_FILE):
            sv.save_settings({"kenh": "thu", "logo_kenh": True, "logo_file": "logo.png"})
            pg = self._trang()
            self._mo(pg, "clip")
            pg.wait_for_function("() => document.getElementById('ctLgAnh').naturalWidth > 0", timeout=10000)
            do = lambda: pg.evaluate("""() => {                              // noqa: E731
              const lg = document.getElementById('ctLg'), man = document.getElementById('ctMan');
              const a = lg.getBoundingClientRect(), b = man.getBoundingClientRect();
              return {hien: getComputedStyle(lg).display !== 'none', so: document.getElementById('ctLgSo').textContent,
                      x: (a.left - b.left) / b.width * 100, y: (a.top - b.top) / b.height * 100,
                      w: a.width / b.width * 100, h: a.height / b.height * 100,
                      mac: document.getElementById('ctLgMac').disabled};
            }""")
            d0 = do()
            # mặc định như bước ④ với khung 640×360: rộng 76px (11,9%), lề 12px → x ≈ 86,25%, y ≈ 3,3%
            self.assertTrue(d0["hien"])
            self.assertIn("góc phải trên", d0["so"])
            self.assertTrue(d0["mac"])                                        # ↺ mờ khi đang mặc định
            self.assertAlmostEqual(d0["w"], 76 / 640 * 100, delta=0.6)
            self.assertAlmostEqual(d0["x"], (640 - 76 - 12) / 640 * 100, delta=0.6)
            self.assertAlmostEqual(d0["h"], d0["w"] / 2 * 640 / 360, delta=0.8)   # PNG 2:1 → cao = w/2 theo px
            # Kéo thân sang trái 1/4 khung, xuống 1/4 khung. Trang còn đang cuộn khung vào tầm nhìn
            # (scroll mượt) → đợi cuộn xong rồi mới đo toạ độ, không thì chuột rơi xuống video.
            pg.locator("#ctLg").hover()
            self._doi_cuon_xong(pg)
            lg = pg.locator("#ctLg").bounding_box()
            man = pg.locator("#ctMan").bounding_box()
            pg.mouse.move(lg["x"] + lg["width"] / 2, lg["y"] + lg["height"] / 2)
            pg.mouse.down()
            pg.mouse.move(lg["x"] + lg["width"] / 2 - man["width"] / 4, lg["y"] + lg["height"] / 2 + man["height"] / 4, steps=8)
            pg.mouse.up()
            d1 = do()
            self.assertAlmostEqual(d1["x"], d0["x"] - 25, delta=0.8)
            self.assertAlmostEqual(d1["y"], d0["y"] + 25, delta=0.8)
            self.assertAlmostEqual(d1["w"], d0["w"], delta=0.3)
            self.assertFalse(d1["mac"])
            self.assertIn("rộng", d1["so"])
            # Kéo góc dưới-phải sang phải 1/5 khung → bề rộng tăng 20 điểm %, chỗ góc trái trên giữ.
            # Logo vừa kéo xuống có thể lọt dưới mép màn 730px → cuộn góc vào tầm nhìn rồi mới đo.
            pg.locator("#ctLg .ct-lg-goc").hover()
            self._doi_cuon_xong(pg)
            man = pg.locator("#ctMan").bounding_box()
            goc = pg.locator("#ctLg .ct-lg-goc").bounding_box()
            pg.mouse.move(goc["x"] + goc["width"] / 2, goc["y"] + goc["height"] / 2)
            pg.mouse.down()
            pg.mouse.move(goc["x"] + goc["width"] / 2 + man["width"] / 5, goc["y"] + goc["height"] / 2, steps=8)
            pg.mouse.up()
            d2 = do()
            self.assertAlmostEqual(d2["w"], d1["w"] + 20, delta=0.8)
            self.assertAlmostEqual(d2["x"], d1["x"], delta=0.3)
            self.assertAlmostEqual(d2["h"], d2["w"] / 2 * 640 / 360, delta=0.8)
            # 💾 → bản riêng ghi % khung; ô 🏷 khối ④ của form chính vẫn tick
            pg.click("#ctLuu")
            for _ in range(50):
                if ct.logo("tap moi"):
                    break
                pg.wait_for_timeout(100)
            lgd = ct.logo("tap moi")
            self.assertIsNotNone(lgd)
            self.assertAlmostEqual(lgd["x"], d2["x"], delta=0.8)
            self.assertAlmostEqual(lgd["w"], d2["w"], delta=0.8)
            self.assertEqual(pg.locator("#ctLgNguon").text_content(), "riêng video này")
            # 📌 Lưu logo làm mặc định (14/12/2026) → bản chung = chỗ đang thấy, video này bỏ riêng
            pg.click("#ctLgLuuMd")
            for _ in range(50):
                if sv.load_settings().get("logo_vitri"):
                    break
                pg.wait_for_timeout(100)
            chung = sv.load_settings().get("logo_vitri")
            self.assertIsNotNone(chung)
            self.assertAlmostEqual(chung["x"], d2["x"], delta=0.8)
            self.assertIsNone(ct.logo("tap moi"))
            self.assertEqual(pg.locator("#ctLgNguon").text_content(), "mặc định đã lưu")
            self.assertTrue(pg.locator("#ctLgTheo").is_disabled())
            # ↺ góc phải trên → về góc phải trên ngay trên hình; 💾 → bản RIÊNG góc phải trên,
            # mặc định 📌 giữ nguyên
            pg.click("#ctLgMac")
            d3 = do()
            self.assertAlmostEqual(d3["x"], d0["x"], delta=0.3)
            self.assertAlmostEqual(d3["w"], d0["w"], delta=0.3)
            pg.click("#ctLuu")
            for _ in range(50):
                if ct.logo("tap moi"):
                    break
                pg.wait_for_timeout(100)
            self.assertAlmostEqual(ct.logo("tap moi")["x"], d0["x"], delta=0.8)
            self.assertEqual(sv.load_settings().get("logo_vitri"), chung)
            # ↩ theo mặc định + 💾 → bỏ bản riêng, logo về chỗ 📌
            pg.click("#ctLgTheo")
            self.assertAlmostEqual(do()["x"], chung["x"], delta=0.3)
            pg.click("#ctLuu")
            for _ in range(50):
                if not ct.logo("tap moi"):
                    break
                pg.wait_for_timeout(100)
            self.assertIsNone(ct.logo("tap moi"))
            sv.save_settings({"logo_vitri": None})
            # Tắt ô → lớp ẩn
            pg.uncheck("#ctLgBat")
            self.assertFalse(do()["hien"])
            pg.check("#ctLgBat")
            # Bản ĐÃ DỰNG ④ (khung mở mặc định vào đây): lớp logo VẪN kéo được, có ghi chú logo cũ còn trong video
            self._mo(pg, "")
            d4 = do()
            self.assertTrue(d4["hien"])
            self.assertFalse(pg.locator("#ctLgCu").is_hidden())             # câu nhắc dòng riêng (14/12/2026)
            self.assertIn("dựng lại", pg.locator("#ctLgCu").text_content())
            self.assertEqual(self.loi, [])
            pg.context.close()
        sv.save_settings({"kenh": "", "logo_kenh": False, "logo_file": ""})


if __name__ == "__main__":
    unittest.main()
