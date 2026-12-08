# -*- coding: utf-8 -*-
"""📂 Thêm từ máy = hộp chọn file CỦA WINDOWS (08/12/2026 — user: "ấn là mở cửa sổ lên cho tôi
chọn, mở đi đâu cũng được", thay bảng liệt kê thư mục tải về). Server mở web/chon_tep.py qua
subprocess rồi trả đường dẫn về — ở đây subprocess được giả, KHÔNG mở hộp thoại thật."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from fastapi.testclient import TestClient  # noqa: E402

with patch("threading.Thread.start"):
    from myvoice.web import core, server  # noqa: E402


class ChonTepTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="chontep_"))
        self.f1 = self.tmp / "a.mp4"
        self.f1.write_bytes(b"x")
        self.c = TestClient(server.app)
        self.c.cookies.set(server.COOKIE, server.TOKEN)
        self.goi = []

    def _run_gia(self, stdout, rc=0, stderr=""):
        def run(cmd, **kw):
            self.goi.append(cmd)
            return SimpleNamespace(returncode=rc, stdout=stdout, stderr=stderr)
        return run

    def test_tra_duong_dan_da_chon_kem_dau_da_lam(self):
        mat = str(self.tmp / "khong_co.mp4")
        with patch.object(subprocess, "run", self._run_gia(json.dumps([str(self.f1), mat]))), \
             patch.object(core, "source_progress", lambda: {}):
            r = self.c.post("/api/chon-tep")
        d = r.json()
        self.assertEqual([f["path"] for f in d["files"]], [str(self.f1)])   # file không còn → bỏ
        self.assertEqual(d["files"][0]["name"], "a.mp4")
        self.assertIn("episode", d["files"][0])
        # Gọi đúng script chon_tep.py của myvoice, mở sẵn thư mục Tải về.
        self.assertEqual(Path(self.goi[0][1]).name, "chon_tep.py")
        self.assertEqual(Path(self.goi[0][1]).parent, server.WEB_DIR)

    def test_cancel_va_loi(self):
        with patch.object(subprocess, "run", self._run_gia("[]")):
            self.assertEqual(self.c.post("/api/chon-tep").json(), {"files": []})
        with patch.object(subprocess, "run", self._run_gia("", rc=1, stderr="Traceback\nTclError: no display")):
            self.assertIn("TclError", self.c.post("/api/chon-tep").json()["error"])

    def test_dang_mo_thi_khong_mo_them(self):
        server._CHON_TEP_LOCK.acquire()
        try:
            self.assertIn("đang mở sẵn", self.c.post("/api/chon-tep").json()["error"])
        finally:
            server._CHON_TEP_LOCK.release()

    def test_route_cu_da_bo(self):
        self.assertEqual(self.c.get("/api/tep-nguon").status_code, 404)


if __name__ == "__main__":
    unittest.main()
