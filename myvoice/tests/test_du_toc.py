# -*- coding: utf-8 -*-
"""17/12/2026: Windows hạ tốc việc chạy ngầm làm nhận diện chậm gấp đôi → hàng đợi khoá đủ tốc."""
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from myvoice.scripts import du_toc
from myvoice.web import jobs

CHA = ("import subprocess,sys,time;time.sleep(.3);"
       "subprocess.run([sys.executable,'-c','import time;time.sleep(1.5)'])")


@unittest.skipUnless(sys.platform == "win32", "chỉ Windows")
class DuTocTests(unittest.TestCase):
    def test_bat_that_va_pid_khong_co(self):
        import os
        self.assertTrue(du_toc.bat_du_toc(os.getpid()))
        self.assertFalse(du_toc.bat_du_toc(0))

    def test_bat_ca_tien_trinh_chau_sinh_sau(self):
        pids, that = set(), du_toc.bat_du_toc
        with patch.object(du_toc, "bat_du_toc", lambda pid: pids.add(pid) or that(pid)):
            p = subprocess.Popen([sys.executable, "-c", CHA], creationflags=0x08000000)
            dung = du_toc.theo_doi(p.pid, nhip=0.1)
            p.wait()
            dung.set()
        self.assertIn(p.pid, pids)
        self.assertGreaterEqual(len(pids), 2)

    def test_hang_doi_goi_va_bao_het_buoc(self):
        import threading
        co = threading.Event()
        with patch("threading.Thread.start"):
            r = jobs.JobRunner()
        r.note = lambda *_a: None
        with patch.object(du_toc, "theo_doi", return_value=co) as goi:
            ma = r._run_step(jobs.Step(label="x", argv=[sys.executable, "-c", "raise SystemExit(3)"]))
        self.assertEqual((ma, goi.call_count, co.is_set()), (3, 1, True))
        with patch.object(du_toc, "theo_doi", side_effect=OSError):        # tối ưu hỏng, việc vẫn chạy
            self.assertEqual(r._run_step(jobs.Step(label="x", argv=[sys.executable, "-c", "pass"])), 0)


if __name__ == "__main__":
    unittest.main()
