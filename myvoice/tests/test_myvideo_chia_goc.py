# -*- coding: utf-8 -*-
"""Lối CẮT GỐC TRƯỚC của myvideo (06/12/2026) — user: "tách trước thành từng video 1h, xấp xỉ,
cắt ở khoảng lặng; để một thư mục video gốc đoạn 1 2 3 4; dựa vào đó nhận diện, dịch, làm
xong các bước từ đầu đến cuối của từng video 1h rồi mới ghép lại; giao diện biểu thị tập đó
đang làm đến đoạn nào".

Có ffmpeg thật: dựng một video 4 phút (hình testsrc, tiếng sine có 3 giây im mỗi 30 giây) rồi
cắt bằng chia_goc.py --phut 1 → 4 đoạn; ghép lại bằng chay_doan.py --chi-ghep. Server qua
TestClient, output/cài đặt trỏ sang thư mục tạm."""
import json
import os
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
for _p in (str(REPO), str(REPO / "myvideo")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
with patch.object(threading.Thread, "start", lambda self: None):     # không bật luồng nền
    from myvideo.web import chinhtruoc as ct, server as sv, steps as st
import doan  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

PY = sys.executable
MYVIDEO = REPO / "myvideo"
TMP = Path(tempfile.mkdtemp(prefix="chiagoc_"))
NGUON = TMP / "nguon" / "Phim Dai.mp4"


def _tao(p: Path, noi_dung: bytes = b"x") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(noi_dung)
    return p


def _dung_nguon() -> None:
    """Video 240 s, 25 fps, keyframe mỗi 2 s; tiếng im 3 giây cuối mỗi 30 giây (27–30, 57–60…)."""
    NGUON.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "testsrc=size=160x90:rate=25:duration=240",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=240",
                    "-af", "volume='if(lt(mod(t,30),27),1,0)':eval=frame",
                    "-c:v", "libx264", "-preset", "ultrafast", "-g", "50", "-c:a", "aac", "-shortest",
                    str(NGUON)], check=True, timeout=300)


def setUpModule():
    _dung_nguon()


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def _chia(out_dir: Path, phut: float = 1, speed: float = 0.8) -> subprocess.CompletedProcess:
    return subprocess.run([PY, "-I", str(MYVIDEO / "chia_goc.py"), str(NGUON), "--out-dir", str(out_dir),
                           "--phut", str(phut), "--speed", str(speed)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)


class KeHoachGocTests(unittest.TestCase):
    def test_chia_deu_lam_tron(self):
        self.assertEqual(len(doan.ke_hoach_goc(240, 1)), 4)
        self.assertEqual(len(doan.ke_hoach_goc(80 * 60, 60)), 1)      # 80 phút: chưa đủ 1,5 lần
        self.assertEqual(len(doan.ke_hoach_goc(90 * 60, 60)), 2)      # 90 phút → 2 × 45
        self.assertEqual(len(doan.ke_hoach_goc(10 * 3600, 60)), 10)
        kh = doan.ke_hoach_goc(10 * 3600, 60)
        self.assertEqual(kh[0][0], 0.0)
        self.assertEqual(kh[-1][1], 36000.0)
        for (_a, b), (c, _d) in zip(kh, kh[1:]):
            self.assertEqual(b, c)


class ChiaGocScriptTests(unittest.TestCase):
    def setUp(self):
        self.out = TMP / "out_script" / "Phim Dai"
        shutil.rmtree(self.out.parent, ignore_errors=True)
        self.out.mkdir(parents=True)

    def test_video_ngan_khong_cat(self):
        r = _chia(self.out, phut=60)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertFalse((self.out / doan.GOC_TEN).exists())

    def test_cat_4_doan_tai_khoang_lang_va_ghi_so(self):
        r = _chia(self.out, phut=1)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        g = self.out / doan.GOC_TEN
        ten = sorted(p.name for p in g.iterdir())
        self.assertEqual(ten, ["doan01.mp4", "doan02.mp4", "doan03.mp4", "doan04.mp4"])
        dai = [doan.thoi_luong(g / t) for t in ten]
        self.assertAlmostEqual(sum(dai), 240, delta=1.5)
        for d in dai:
            self.assertGreater(d, 50)
            self.assertLess(d, 70)
        so = doan.doc_so(self.out / "video_x0.8")
        self.assertTrue(so and so["chia_goc"])
        self.assertEqual([d["ten"] for d in so["doan"]],
                         ["doan01_x0.8", "doan02_x0.8", "doan03_x0.8", "doan04_x0.8"])
        self.assertEqual([d["goc"] for d in so["doan"]], ten)
        # Mốc cắt rơi vào khoảng lặng 57–60 s (giữa 58,5) rồi dính keyframe (2 s) → 58 hoặc 60.
        for d in so["doan"][:-1]:
            self.assertIn(round(d["den_goc"]) % 60, (58, 0), d)
        self.assertTrue(doan.la_chia_goc(self.out / "video_x0.8"))
        self.assertEqual(len(doan.goc_cac_doan(self.out / "video_x0.8")), 4)
        # Chạy lại: đoạn đã có thì không cắt lại (mtime giữ nguyên), mốc dùng lại từ sổ.
        mt = [(g / t).stat().st_mtime_ns for t in ten]
        r2 = _chia(self.out, phut=1)
        self.assertEqual(r2.returncode, 0, r2.stdout)
        self.assertIn("Dùng lại mốc cắt", r2.stdout)
        self.assertEqual(mt, [(g / t).stat().st_mtime_ns for t in ten])


class ChiGhepTests(unittest.TestCase):
    """chay_doan.py --chi-ghep: ghép bước ① (video + SRT) từ các đoạn; bước thiếu thì báo."""
    def setUp(self):
        self.out = TMP / "out_ghep" / "Phim Dai"
        shutil.rmtree(self.out.parent, ignore_errors=True)
        self.out.mkdir(parents=True)
        self.assertEqual(_chia(self.out, phut=1).returncode, 0)
        for k in range(1, 5):          # giả bước ① của từng đoạn: video chậm = chính đoạn gốc, SRT 1 câu
            shutil.copy(self.out / doan.GOC_TEN / f"doan{k:02d}.mp4", self.out / f"doan{k:02d}_x0.8.mp4")
            (self.out / f"doan{k:02d}_x0.8.srt").write_text(
                f"1\n00:00:01,000 --> 00:00:03,000\ncâu đoạn {k}\n", encoding="utf-8")

    def _ghep(self, buoc: str) -> subprocess.CompletedProcess:
        return subprocess.run([PY, "-I", str(MYVIDEO / "chay_doan.py"), "--base", str(self.out / "video_x0.8"),
                               "--buoc", buoc, "--chi-ghep"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)

    def test_ghep_cham(self):
        r = self._ghep("cham")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertAlmostEqual(doan.thoi_luong(self.out / "video_x0.8.mp4"), 240, delta=1.5)
        cues = doan.doc_srt(self.out / "video_x0.8.srt")
        self.assertEqual(len(cues), 4)
        self.assertEqual([c[2] for c in cues], [f"câu đoạn {k}" for k in range(1, 5)])
        for k, c in enumerate(cues):   # mốc cộng theo thời lượng thật từng đoạn (~60 s)
            self.assertAlmostEqual(c[0], 1 + 60 * k, delta=3)

    def test_toc_doan_them_vao_lenh_4_tung_doan(self):
        """⏩ 06/12/2026 (user): lối chia sau ① — chay_doan nhận --toc-doan 1.15 và thêm --toc-do
        1.15 vào lệnh ④ của TỪNG đoạn (video không chia thì không); 1 / đã có --toc-do thì thôi."""
        sys.path.insert(0, str(MYVIDEO))
        import chay_doan
        self.assertEqual(chay_doan.them_toc_doan(["a", "b"], "1.15"), ["a", "b", "--toc-do", "1.15"])
        self.assertEqual(chay_doan.them_toc_doan(["a"], "1"), ["a"])
        self.assertEqual(chay_doan.them_toc_doan(["a"], "xx"), ["a"])
        self.assertEqual(chay_doan.them_toc_doan(["a", "--toc-do", "1.3"], "1.15"), ["a", "--toc-do", "1.3"])
        # Chạy thật: lệnh ④ giả in argv — 4 đoạn đều có --toc-do 1.15 (thiếu _sub.mp4 nên rc 1, không ghép).
        r = subprocess.run([PY, "-I", str(MYVIDEO / "chay_doan.py"), "--base", str(self.out / "video_x0.8"),
                            "--buoc", "gan", "--toc-doan", "1.15", "--",
                            PY, "-c", "import sys; print('ARGV', sys.argv[1:])", f"{self.out / 'video_x0.8'}.mp4"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        self.assertEqual(r.stdout.count("'--toc-do', '1.15'"), 4, r.stdout + r.stderr)
        self.assertIn("doan03_x0.8.mp4", r.stdout)

    def test_tatca_thieu_dich_thi_bao_nhung_van_ghep_cham(self):
        r = self._ghep("tatca")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertTrue((self.out / "video_x0.8.mp4").is_file())
        self.assertIn("dich", r.stdout)
        self.assertFalse((self.out / "video_x0.8_vi.srt").exists())


class StepsGocTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = TMP / "out_steps"
        cls.caidat = TMP / "web_settings_steps.json"
        cls._va = [patch.object(sv, "SETTINGS_FILE", cls.caidat),
                   patch.object(sv, "OUTPUT_DIR", cls.out), patch.object(st, "OUTPUT_DIR", cls.out),
                   patch.object(ct, "KHO_FILE", TMP / "chinh_truoc.json"),
                   patch.object(ct, "XEM_DIR", TMP / "xemtruoc"),
                   patch.object(sv.q, "note", lambda *a, **k: None)]
        for p in cls._va:
            p.start()
        cls.c = TestClient(sv.app)
        cls.c.cookies.set(sv.COOKIE, sv.TOKEN)

    @classmethod
    def tearDownClass(cls):
        for p in cls._va:
            p.stop()

    def setUp(self):
        shutil.rmtree(self.out, ignore_errors=True)
        self.out.mkdir()
        self.caidat.write_text("{}", encoding="utf-8")
        self.s = dict(sv.DEFAULTS, speed="0.8", chia_goc=True, chia_goc_phut="1",
                      xuat_short=False, xuat_1h=False, cho_chinh=[str(NGUON)])
        self.base = self.out / "Phim Dai" / "video_x0.8"

    def _nhan(self, steps):
        return [x.label for x in steps]

    def test_build_tatca_cat_goc_roi_tung_doan_roi_ghep(self):
        title, steps, err = st.build("tatca", str(NGUON), self.s)
        self.assertEqual(err, "")
        self.assertIn("✂4", title)
        nhan = self._nhan(steps)
        self.assertTrue(nhan[0].startswith("✂ Cắt video gốc"), nhan[0])
        self.assertIn("chia_goc.py", " ".join(steps[0].argv))
        # 4 đoạn × ①②③④ theo thứ tự từng đoạn trọn vẹn, rồi 🧩 ghép.
        tt = [n for n in nhan if "· đoạn" in n]
        self.assertEqual(len(tt), 16)
        self.assertEqual([n[0] for n in tt], list("①②③④") * 4)
        self.assertTrue(all(f"· đoạn {k}/4" in n for k in range(1, 5) for n in tt[(k - 1) * 4:k * 4]), tt)
        self.assertTrue(nhan[-1].startswith("🧩 Ghép"), nhan[-1])
        self.assertIn("--chi-ghep", steps[-1].argv)
        # Lệnh ① đoạn 1: nguồn = goc/doan01.mp4, --ten doan01, --out-dir thư mục video, KHÔNG --chia-doan.
        b1 = steps[1].argv
        self.assertIn(str(self.out / "Phim Dai" / doan.GOC_TEN / "doan01.mp4"), b1)
        self.assertEqual(b1[b1.index("--ten") + 1], "doan01")
        self.assertEqual(b1[b1.index("--out-dir") + 1], str(self.out / "Phim Dai"))
        self.assertNotIn("--chia-doan", b1)
        # ②③④ của đoạn KHÔNG bọc chay_doan (một đoạn không có sổ con), ④ không gắn hook tự đăng.
        for x in steps[2:5]:
            self.assertNotIn("chay_doan.py", " ".join(x.argv), x.label)
            self.assertIsNone(x.on_success)
        self.assertIn(str(self.out / "Phim Dai" / "doan01_x0.8.srt"), steps[2].argv)

    def test_tang_toc_tung_doan_truoc_khi_ghep(self):
        """⏩ 06/12/2026 (user: "tách ra làm nhiều video nhỏ tốc độ 0.8, dịch + gắn sub xong thì tăng
        115% rồi mới ghép; chỉnh được ở web"): lối cắt gốc trước → ④ của TỪNG đoạn có --toc-do
        1.15, ①②③ và 🧩 ghép không; ô ghep_tocdo = 1 → không; bản dọc giữ tốc độ riêng (doc_tocdo);
        lối chia sau ① → vỏ chay_doan mang --toc-doan; ô form lưu vào ghep_tocdo."""
        _, steps, err = st.build("tatca", str(NGUON), self.s)
        self.assertEqual(err, "")
        bon = [x for x in steps if x.label.startswith("④") and "· đoạn" in x.label]
        self.assertEqual(len(bon), 4)
        for x in bon:
            self.assertEqual(x.argv[x.argv.index("--toc-do") + 1], "1.15", x.label)
            self.assertEqual(x.argv.count("--toc-do"), 1)
        for x in steps:
            if not (x.label.startswith("④") and "· đoạn" in x.label):
                self.assertNotIn("--toc-do", x.argv, x.label)
                self.assertNotIn("--toc-doan", x.argv, x.label)
        _, steps1, _ = st.build("tatca", str(NGUON), dict(self.s, ghep_tocdo="1"))
        self.assertFalse(any("--toc-do" in x.argv for x in steps1))
        _, steps2, _ = st.build("tatca", str(NGUON), dict(self.s, ghep_tocdo="1,3"))   # dấu phẩy
        self.assertEqual(next(x.argv[x.argv.index("--toc-do") + 1] for x in steps2 if "--toc-do" in x.argv), "1.3")
        # Bản dọc dựng từ bản ghép ① (chưa tăng tốc): --toc-do duy nhất = doc_tocdo, không lấy ghep_tocdo.
        argv_doc = st._doc_bien_the("short", str(NGUON), self.base, dict(self.s, doc_tocdo="1.05", xuat_short=True))
        self.assertEqual(argv_doc.count("--toc-do"), 1)
        self.assertEqual(argv_doc[argv_doc.index("--toc-do") + 1], "1.05")
        # Lối chia sau ① (cách cũ): vỏ chay_doan nhận --toc-doan, lệnh ④ bên trong KHÔNG có --toc-do.
        s_sau = dict(self.s, chia_goc=False, chiadoan=True)
        argv = st._steps_for(["gan"], str(NGUON), self.base, s_sau)[0].argv
        vo, trong = argv[:argv.index("--")], argv[argv.index("--") + 1:]
        self.assertEqual(vo[vo.index("--toc-doan") + 1], "1.15")
        self.assertNotIn("--toc-do", trong)
        self.assertNotIn("--toc-doan", st._steps_for(["giong"], str(NGUON), self.base, s_sau)[0].argv)
        # Ô form: lưu cùng ✂ Video dài; trang có ô; rỗng → 1.15; ngoài 1–2 kẹp lại.
        self.assertEqual(sv._chia_tu_form({"chia_kieu": "goc", "chia_phut": "60", "ghep_tocdo": "1.25"}.get)["ghep_tocdo"], "1.25")
        self.assertEqual(sv._chia_tu_form({"chia_kieu": "khong", "ghep_tocdo": "5"}.get)["ghep_tocdo"], "2")
        self.assertNotIn("ghep_tocdo", sv._chia_tu_form({"chia_kieu": "goc", "chia_phut": "60"}.get))
        self.assertIn('name="ghep_tocdo"', self.c.get("/").text)

    def test_video_ngan_hoac_tat_o_thi_nhu_cu(self):
        s = dict(self.s, chia_goc_phut="60")
        title, steps, _ = st.build("tatca", str(NGUON), s)
        self.assertNotIn("✂", title)
        self.assertTrue(self._nhan(steps)[0].startswith("①"))
        self.assertIn("--chia-doan", steps[0].argv)        # lối cũ 30 phút vẫn là dự phòng
        s = dict(self.s, chia_goc=False)
        title, steps, _ = st.build("tatca", str(NGUON), s)
        self.assertNotIn("✂", title)

    def test_flags_resume_single_files_of(self):
        self.assertEqual(_chia(self.base.parent, phut=1).returncode, 0)
        rel = "Phim Dai/video_x0.8"
        r = st._flags(rel)
        self.assertTrue(r["chia_goc"])
        self.assertEqual(r["doan"], 4)
        self.assertEqual(r["goc_dir"], str(self.base.parent / doan.GOC_TEN))
        self.assertEqual(r["doan_xong"], {"cham": 0, "dich": 0, "giong": 0, "gan": 0})
        # Đoạn 1 xong trọn, đoạn 2 xong ①②.
        for hau in (".mp4", ".srt", "_vi.srt", "_vi_audio.wav", "_vi_sapxep.srt", "_sub.mp4"):
            _tao(self.base.parent / f"doan01_x0.8{hau}")
        for hau in (".mp4", ".srt", "_vi.srt"):
            _tao(self.base.parent / f"doan02_x0.8{hau}")
        r = st._flags(rel)
        self.assertEqual(r["doan_xong"], {"cham": 2, "dich": 2, "giong": 1, "gan": 1})
        self.assertTrue(r["doan_tt"][0]["gan"] and not r["doan_tt"][1]["gan"])
        # ⏩: đoạn 1 không xếp gì, đoạn 2 chỉ ③④, đoạn 3–4 đủ ①②③④, không cắt lại, có ghép.
        title, steps, err = st.resume(rel, self.s)
        self.assertEqual(err, "")
        nhan = self._nhan(steps)
        self.assertIn("⏩ ✂4", title)
        self.assertFalse(any(n.startswith("✂ Cắt") for n in nhan), nhan)
        self.assertFalse(any("đoạn 1/4" in n for n in nhan), nhan)
        self.assertEqual([n[0] for n in nhan if "đoạn 2/4" in n], ["③", "④"])
        self.assertEqual([n[0] for n in nhan if "đoạn 3/4" in n], ["①", "②", "③", "④"])
        # 🧩 ghép đứng sau đoạn cuối, rồi mới tới 📑 SEO / 🖼 thumb còn thiếu (trên bản ghép).
        i_ghep = next(i for i, n in enumerate(nhan) if n.startswith("🧩 Ghép"))
        self.assertTrue(all("· đoạn" in n for n in nhan[:i_ghep]), nhan)
        self.assertEqual([n[:1] for n in nhan[i_ghep + 1:]], ["📑", "🖼"], nhan)
        # Hàng cắt gốc chưa có bản ghép vẫn ra một hàng ở bảng, không phải "chỉ còn file đoạn".
        hang = [x for x in st.scan_rows() if x["base"] == rel]
        self.assertEqual(len(hang), 1)
        self.assertFalse(hang[0]["chi_doan"])
        # Nút ② bấm tay: ② cho cả 4 đoạn (kể cả đoạn đã có) + ghép ②.
        title, steps, err = st.single(rel, "dich", self.s)
        self.assertEqual(err, "")
        nhan = self._nhan(steps)
        self.assertEqual(sum(n.startswith("②") for n in nhan), 4)
        self.assertTrue(nhan[-1].startswith("🧩 Ghép"))
        # 🗑 dọn cả goc/.
        ten = {p.name for p in st.files_of(rel)}
        self.assertTrue(ten == {"Phim Dai"} or doan.GOC_TEN in ten, ten)

    def test_bang_hien_dai_doan_va_nut_thu_muc_goc(self):
        self.assertEqual(_chia(self.base.parent, phut=1).returncode, 0)
        for hau in (".mp4", ".srt", "_vi.srt", "_vi_audio.wav", "_vi_sapxep.srt", "_sub.mp4"):
            _tao(self.base.parent / f"doan01_x0.8{hau}")
        viec = {"id": 1, "title": "Phim Dai/video_x0.8 — ▶ ✂4 ①②③④", "status": "running",
                "step_index": 6, "step_total": 18, "started": "10:00:00",
                "step_label": "② Dịch Gemini → SRT tiếng Việt · đoạn 2/4",
                "steps": ["✂ Cắt video gốc thành đoạn (4 đoạn ~1 phút)"] + [
                    f"{b} · đoạn {k}/4" for k in range(1, 5) for b in "①②③④"] + ["🧩 Ghép các đoạn → bản cả bài (4 đoạn)"]}
        tt = {"current": viec, "pending": [], "history": [], "paused": False, "tail": ["lô 3/9 … 33%"]}
        with patch.object(sv.q, "state", lambda: tt):
            r = self.c.get("/partials/bang")
        self.assertEqual(r.status_code, 200)
        h = r.text
        self.assertIn("doanstrip", h)
        self.assertIn("📋 Thư mục gốc", h)
        self.assertIn(str(self.base.parent / doan.GOC_TEN), h)
        chips = re.findall(r'class="dchip ([a-z]+)"', h)
        self.assertEqual(chips, ["xong", "dang", "chua", "chua"], chips)
        self.assertIn("đang đoạn <b>2/4</b>", h)
        self.assertIn(">1/4</span>", h)                          # ô ①: 1/4 đoạn xong
        self.assertIn("lô 3/9", h)                                # ô ②: 🔄 33% lô 3/9 · đoạn 2 (06/12/2026)
        self.assertIn("<b>33%</b>", h)
        self.assertIn("đoạn 2</span>", h)
        self.assertIn("· đoạn 2/4", h)                           # cột ⏱ Trạng thái ghi nhãn bước
        # ▾ Sổ xuống (06/12/2026): nút ở hàng cha + hàng con ẩn sẵn với bảng từng đoạn.
        self.assertIn("▾ Xem 4 đoạn", h)
        self.assertRegex(h, r'<tr class="doanrow" data-cua="[^"]*video_x0\.8" hidden>')
        con = h[h.index('class="doanbang"'):]
        con = con[:con.index("</table>")]
        dong = re.findall(r'<tr class="(dang|loi|xong|)">', con)
        self.assertEqual(dong, ["xong", "dang", "", ""], dong)
        self.assertIn("doan01.mp4", con)
        self.assertIn("phút gốc", con)
        self.assertEqual(con.count("✔"), 4 + 1)                   # đoạn 1: ①②③④ ✔ + "xong trọn"
        self.assertIn("🔄 33%", con)                              # đoạn 2, ô ②: đang chạy + % từ tail
        self.assertIn("🔄 đang ② Dịch Gemini → SRT tiếng Việt", con)
        self.assertIn("⏳ chưa bắt đầu", con)
        self.assertIn(str(self.base.parent / doan.GOC_TEN) + "\\doan03.mp4", con)

    def test_phan_dang_lam_tu_dong_cuoi(self):
        """🔄 06/12/2026: server._phan_tu đọc phần đang làm theo bước từ vài dòng cuối."""
        self.assertEqual(sv._phan_tu(["⏳  54.6%  [12:30] 他说的对"], "① Chậm"), ("tới 12:30", 54))
        self.assertEqual(sv._phan_tu(["📤 Gửi lô 3/9 (40 câu)..."], "② Dịch"), ("lô 3/9", 33))
        self.assertEqual(sv._phan_tu(["  ⏳  54.6%  [212/388] câu 215: 'x'"], "③ Tạo giọng"), ("câu 212/388", 54))
        self.assertEqual(sv._phan_tu(["⏳  40.0%  [24:00/60:00] đã dựng"], "④ Vẽ sub"), ("dựng tới 24:00 / 60:00", 40))
        self.assertEqual(sv._phan_tu(["frame= 120 fps=24"], "④ Vẽ sub"), ("", None))
        self.assertEqual(sv._phan_tu([], "🧩 Ghép"), ("", None))

    def test_luu_o_chia_kieu(self):
        g = {"chia_kieu": "goc", "chia_phut": "90"}.get
        d = sv._chia_tu_form(g)
        self.assertEqual((d["chia_goc"], d["chiadoan"], d["chia_goc_phut"], d["chiadoan_phut"]),
                         (True, True, "90", "30"))
        d = sv._chia_tu_form({"chia_kieu": "sau", "chia_phut": "25"}.get)
        self.assertEqual((d["chia_goc"], d["chiadoan"], d["chiadoan_phut"]), (False, True, "25"))
        d = sv._chia_tu_form({"chia_kieu": "khong"}.get)
        self.assertEqual((d["chia_goc"], d["chiadoan"]), (False, False))
        d = sv._chia_tu_form({"chiadoan": "on", "chiadoan_phut": "40"}.get)   # trang cũ
        self.assertEqual((d["chiadoan"], d["chiadoan_phut"]), (True, "40"))
        self.assertNotIn("chia_goc", d)


if __name__ == "__main__":
    unittest.main()
