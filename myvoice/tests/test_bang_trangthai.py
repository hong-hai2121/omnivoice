# -*- coding: utf-8 -*-
"""Cột ⏱ Trạng thái + thanh tình hình hàng đợi ở bảng Kết quả myvideo (04/12/2026).

User: "cột trạng thái khó xem nó làm tới đâu quá, tôi đợi mà chả biết lúc nào đang làm,
lúc nào bị lỗi và dừng rồi". Mỗi hàng phải nói: 🔄 đang chạy bước nào (+ % + dòng cuối),
⏳ chờ thứ mấy, ❌ LỖI lúc nào ở bước nào kèm dòng lỗi cuối, ⏹ đã dừng, ✅ xong lúc nào.
jobs.py giữ chi_tiet (dòng lỗi cuối của bước hỏng) và state()["tail"]."""
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
with patch.object(threading.Thread, "start", lambda self: None):
    from myvideo.web import server as web
    from myvoice.web import jobs

BUOC = ["① Chậm video + SRT tiếng Trung", "② Dịch SRT", "③ Tạo giọng + xếp", "④ Vẽ sub cứng + thay tiếng"]
A = "Phim A/Phim A_x0.8"


def _viec(title, status="running", i=0, steps=BUOC, **k):
    d = {"id": 1, "title": title, "status": status, "step_index": i, "step_total": len(steps),
         "step_label": steps[i] if i < len(steps) else "", "steps": steps, "created": "18:00:00",
         "started": "18:08:38", "finished": "", "message": "", "chi_tiet": ""}
    d.update(k)
    return d


def _tt(**k):
    d = {"paused": False, "pause_reason": "", "current": None, "pending": [], "history": [],
         "busy": False, "tail": []}
    d.update(k)
    return d


class TrangThaiHangTests(unittest.TestCase):
    def test_dang_chay_co_buoc_gio_phan_tram_dong_cuoi(self):
        tt = _tt(current=_viec(f"{A} — ▶ ①②③④", i=2),
                 tail=["[12/703] câu…", "⏳  54.6%  [118:30] 妈的"])
        r = web._trangthai_hang(A, tt)
        self.assertEqual(r["kind"], "chay")
        self.assertEqual((r["i"], r["n"]), (3, 4))
        self.assertTrue(r["buoc"].startswith("③"))
        self.assertEqual(r["pct"], 54)
        self.assertEqual(r["tu"], "18:08:38")
        self.assertIn("54.6%", r["dong"])

    def test_dang_cho_biet_thu_may_va_sau_viec_nao(self):
        tt = _tt(current=_viec("Phim X_x0.8 — ▶ ①②③④"),
                 pending=[_viec("Phim Y_x0.8 — ▶ ①②③④", "queued"), _viec(f"{A} — ▶ ①②③④", "queued")])
        r = web._trangthai_hang(A, tt)
        self.assertEqual((r["kind"], r["vitri"]), ("cho", 2))
        self.assertIn("Phim X_x0.8", r["truoc"])

    def test_loi_lay_dong_loi_cuoi_va_gio(self):
        h = _viec(f"{A} — ▶ ①②③④", "failed", i=3, finished="23:06:33",
                  message="Bước “④ Vẽ sub cứng + thay tiếng” lỗi (mã 1).",
                  chi_tiet="[out#0/mp4] Error writing trailer: No space left on device")
        r = web._trangthai_hang(A, _tt(history=[h]))
        self.assertEqual(r["kind"], "loi")
        self.assertEqual(r["luc"], "23:06:33")
        self.assertTrue(r["buoc"].startswith("④"))
        self.assertIn("No space left", r["loi"])
        # Không có chi_tiet thì lấy message.
        h2 = dict(h, chi_tiet="")
        self.assertIn("lỗi (mã 1)", web._trangthai_hang(A, _tt(history=[h2]))["loi"])

    def test_dung_xong_va_khong_co_viec(self):
        d = _viec(f"{A} — ▶ ①②③④", "stopped", i=0, finished="18:39:31", chi_tiet="Bạn bấm ⏹ Dừng")
        self.assertEqual(web._trangthai_hang(A, _tt(history=[d]))["kind"], "dung")
        x = _viec(f"{A} — ▶ ①②③④", "done", i=4, finished="23:24:00")
        r = web._trangthai_hang(A, _tt(history=[x]))
        self.assertEqual((r["kind"], r["luc"]), ("xong", "23:24:00"))
        self.assertEqual(web._trangthai_hang(A, _tt())["kind"], "")
        # Việc của video KHÁC không dính vào hàng này.
        self.assertEqual(web._trangthai_hang(A, _tt(history=[_viec("Phim B_x0.8 — ▶", "failed")]))["kind"], "")

    def test_viec_dang_chay_thang_viec_cu_trong_lich_su(self):
        tt = _tt(current=_viec(f"{A} — ▶ ①②③④", i=0),
                 history=[_viec(f"{A} — ▶ ①②③④", "failed", i=3, finished="23:06:33")])
        self.assertEqual(web._trangthai_hang(A, tt)["kind"], "chay")

    def test_hang_nguon_cho_khop_theo_ten(self):
        khop = web._khop_nguon("Phim A")
        self.assertTrue(khop(_viec("Phim A_x0.8 — ▶ ①②③④")))
        self.assertTrue(khop(_viec("Phim A.mp4 — 🧪 thử 3 phút ×0.8 ①②③④")))
        self.assertTrue(khop(_viec("D:\\Nguon\\Phim A.mp4 — 🧪 thử 3 phút")))
        self.assertFalse(khop(_viec("Phim AB_x0.8 — ▶ ①②③④")))
        r = web._trangthai_hang("", _tt(current=_viec("Phim A_x0.8 — ▶ ①②③④")), khop)
        self.assertEqual(r["kind"], "chay")

    def test_pct_doc_tu_dong_cuoi(self):
        self.assertEqual(web._pct_tu(["⏳   8.5%  [18:33] 第二"]), 8)
        self.assertEqual(web._pct_tu(["⬆ Tải lên 40%", "frame=100 fps=30"]), 40)
        self.assertIsNone(web._pct_tu(["frame=26675 fps=251 q=23.0 size=240896KiB"]))
        self.assertIsNone(web._pct_tu([]))


class ThanhTinhHinhTests(unittest.TestCase):
    def test_dang_chay(self):
        hd = web._hd_ctx(_tt(current=_viec(f"{A} — ▶ ①②③④", i=1), pending=[_viec("B — ▶", "queued")],
                            tail=["⏳ 20%"]))
        self.assertEqual(hd["cur"]["i"], 2)
        self.assertEqual(hd["cur"]["pct"], 20)
        self.assertEqual(hd["cho"], 1)
        self.assertTrue(hd["ban"])
        self.assertIsNone(hd["loi"])

    def test_ranh_ma_viec_moi_nhat_loi_thi_bao(self):
        h = [_viec(f"{A} — ▶ ①②③④", "failed", i=0, finished="23:06:33", chi_tiet="❌ ffmpeg nối video lỗi."),
             _viec("B — ▶", "done", finished="22:00:00")]
        hd = web._hd_ctx(_tt(history=h))
        self.assertIsNone(hd["cur"])
        self.assertEqual(hd["loi"]["luc"], "23:06:33")
        self.assertIn("ffmpeg nối video lỗi", hd["loi"]["loi"])
        self.assertFalse(hd["loi"]["dung"])
        # Việc mới nhất xong tốt → không báo gì dù trước đó có việc hỏng.
        hd2 = web._hd_ctx(_tt(history=list(reversed(h))))
        self.assertIsNone(hd2["loi"])

    def test_tam_dung_vi_loi_nguon(self):
        hd = web._hd_ctx(_tt(paused=True, pause_reason="⛔ link đã xoá", pending=[_viec("B — ▶", "queued")]))
        self.assertTrue(hd["paused"])
        self.assertEqual(hd["pause_reason"], "⛔ link đã xoá")


class VeBangTests(unittest.TestCase):
    """Dựng _bang.html thật với các trạng thái — phải thấy chữ, không chỉ màu."""

    def _hang(self, tt, **k):
        r = {"base": A, "id": "base:" + A, "video": True, "srt": True, "vi": False, "audio": False,
             "sub": False, "tl": False, "seo": False, "thumb": False, "yt": False, "fb": False,
             "doan": 0, "chi_doan": False, "soat": None, "thu60": False, "dung": "", "seo_dung": "",
             "seo_tt": "", "sub_path": "", "ten_goc": "Phim A", "co_thu": False, "thu_xong": False,
             "tt": tt}
        r.update(k)
        return r

    def _ve(self, rows, hd=None, cho=()):
        return web.templates.get_template("_bang.html").render(
            rows=rows, cho=list(cho), chi_thu=[], hd=hd or {"paused": False, "ban": False},
            files=[], output_dir="D:/out")

    def test_cot_dang_chay_va_o_buoc_dang_lam(self):
        tt = {"kind": "chay", "buoc": BUOC[1], "i": 2, "n": 4, "tu": "18:08:38", "pct": 54,
              "dong": "⏳ 54.6% [118:30] 妈的", "viec": "x"}
        html = self._ve([self._hang(tt)])
        self.assertIn("⏱ Trạng thái", html)
        self.assertIn("🔄 Đang chạy", html)
        self.assertIn("<b>2/4</b>", html)
        self.assertIn("từ 18:08:38", html)
        self.assertIn('width:54%', html)
        self.assertIn("54.6%", html)
        # Ô ② đang chạy → "⏳ đang làm" thay dấu "—"; ô ③ chưa tới vẫn "—".
        self.assertEqual(html.count("⏳ đang làm"), 1)

    def test_cot_loi_noi_ro_gio_buoc_dong_loi(self):
        tt = {"kind": "loi", "buoc": BUOC[3], "i": 4, "n": 4, "luc": "23:06:33", "viec": "x",
              "loi": "Error writing trailer: No space left on device", "message": "Bước ④ lỗi (mã 1)."}
        html = self._ve([self._hang(tt)])
        self.assertIn('class="ttcell loi"', html)
        self.assertIn("❌ LỖI", html)
        self.assertIn("<b>23:06:33</b>", html)
        self.assertIn("No space left on device", html)
        self.assertIn("không chạy tiếp", html)

    def test_cot_cho_dung_xong_trong(self):
        html = self._ve([self._hang({"kind": "cho", "vitri": 2, "n": 4, "viec": "x", "truoc": "Phim X"})])
        self.assertIn("⏳ Chờ lượt", html)
        self.assertIn("<b>2</b> trong hàng đợi", html)
        self.assertIn("sau «Phim X»", html)
        html = self._ve([self._hang({"kind": "dung", "buoc": BUOC[0], "i": 1, "n": 4, "luc": "18:39:31",
                                      "viec": "x", "loi": "Bạn bấm ⏹ Dừng", "message": ""})])
        self.assertIn("⏹ Đã dừng", html)
        self.assertIn("18:39:31", html)
        html = self._ve([self._hang({"kind": "xong", "luc": "23:24:00", "viec": "x"})])
        self.assertIn("✅ Xong", html)
        html = self._ve([self._hang({"kind": ""})])
        self.assertIn('class="ttcell no"', html)
        # Hàng không mang r.tt (bộ dựng cũ) vẫn vẽ được.
        r = self._hang({"kind": ""}); del r["tt"]
        self.assertIn('class="ttcell no"', self._ve([r]))

    def test_thanh_tinh_hinh(self):
        hd = {"paused": False, "ban": True, "cho": 1, "pause_reason": "", "loi": None,
              "cur": {"viec": "Phim A_x0.8 — ▶ ①②③④", "buoc": BUOC[0], "i": 1, "n": 4, "tu": "18:08:38",
                      "pct": None, "dong": "frame=100"}}
        html = self._ve([], hd)
        self.assertIn("🔄 ĐANG CHẠY", html)
        self.assertIn("còn 1 việc chờ", html)
        self.assertIn('href="/hangdoi"', html)
        hd = {"paused": False, "ban": False, "cho": 0, "pause_reason": "", "cur": None,
              "loi": {"viec": "Phim A_x0.8 — ▶", "buoc": BUOC[3], "luc": "23:06:33", "dung": False,
                      "loi": "❌ ffmpeg nối video lỗi."}}
        html = self._ve([], hd)
        self.assertIn("❌ LỖI", html)
        self.assertIn("ffmpeg nối video lỗi", html)
        self.assertIn("Máy đang RẢNH", html)
        hd = {"paused": True, "ban": False, "cho": 2, "pause_reason": "⛔ link hỏng", "cur": None, "loi": None}
        self.assertIn("⛔ link hỏng", self._ve([], hd))
        # Rảnh, không gì hỏng → không có thanh nào.
        hd = {"paused": False, "ban": False, "cho": 0, "pause_reason": "", "cur": None, "loi": None}
        self.assertNotIn("hdbar", self._ve([], hd))

    def test_hang_nguon_cho_cung_co_trang_thai(self):
        c = {"id": "src:x", "src": "D:/x/Phim C.mp4", "khoa": "phim c", "link": False, "ten": "Phim C.mp4",
             "co_tep": True, "co_thu": False, "ten_goc": "Phim C", "thu_xong": False, "tep_thu": False,
             "tt": {"kind": "chay", "buoc": BUOC[0], "i": 1, "n": 4, "tu": "18:08:38", "pct": None,
                    "dong": "", "viec": "x"}}
        html = self._ve([], cho=[c])
        self.assertIn("🔄 Đang chạy", html)
        self.assertIn("<b>1/4</b>", html)


class JobsChiTietTests(unittest.TestCase):
    def test_dong_loi_uu_tien_dong_co_dau_loi(self):
        r = jobs.JobRunner.__new__(jobs.JobRunner)
        from collections import deque
        r._step_tail = deque(["frame=1", "[out#0/mp4] Error writing trailer: No space left on device",
                              "❌ ffmpeg nối video lỗi.", "   "], maxlen=20)
        self.assertEqual(r._dong_loi(), "❌ ffmpeg nối video lỗi.")
        r._step_tail = deque(["a", "b cuối"], maxlen=20)
        self.assertEqual(r._dong_loi(), "b cuối")
        r._step_tail = deque(maxlen=20)
        self.assertEqual(r._dong_loi(), "")

    def test_as_dict_va_state_co_truong_moi(self):
        j = jobs.Job(id=1, title="t", steps=[], chi_tiet="x")
        self.assertEqual(j.as_dict()["chi_tiet"], "x")
        with patch.object(threading.Thread, "start", lambda self: None):
            r = jobs.JobRunner()
        r._step_tail.extend(["1", "2", "3", "4", "5"])
        self.assertEqual(r.state()["tail"], ["2", "3", "4", "5"])


if __name__ == "__main__":
    unittest.main()
