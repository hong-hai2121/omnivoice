import io
import json
import struct
import tempfile
import threading
import unittest
from unittest.mock import patch
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import os
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_duration import mp4_bytes
import chay_quet
from chay_quet import NO_VIDEO, TIKTOK_MAX_SECONDS, make_server, native_reply, scan_episodes, scan_payload


class ScannerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="gptcode-scanner-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        # Never read the real myvoice settings: no file → video dọc counts as on (myvoice default).
        options = patch("chay_quet.OPTS_FILE", self.root.parent / "khong_co_taogiong_options.json")
        options.start()
        self.addCleanup(options.stop)

    def episode(self, name="A105", files=("facebook.mp4", "[Full] test.mp4", "short.mp4")):
        folder = self.root / name
        folder.mkdir()
        for filename in files:
            # A finished render has a readable MP4 header; an unreadable [Full] is still being written.
            (folder / filename).write_bytes(mp4_bytes(600))
        (folder / "youtube_upload.json").write_text(
            json.dumps({"title": "Ti\u1ebfng Vi\u1ec7t", "episode": "105"}), encoding="utf-8")
        return folder

    def test_full_priority_short_and_metadata(self):
        folder = self.episode()
        row = scan_episodes(self.root)["muc"][0]
        self.assertEqual(row["video"], str(folder / "[Full] test.mp4"))
        self.assertEqual(row["tieu_de"], "Truy\u1ec7n Full Ti\u1ebfng Vi\u1ec7t")
        self.assertTrue(row["hashtag"].startswith("#MimiAudioSo105 "))
        self.assertEqual(scan_episodes(self.root, "ngan")["muc"][0]["video"], str(folder / "short.mp4"))

    def test_half_is_distinct_from_full_and_short(self):
        folder = self.episode(files=("[Full] test.mp4", "Full \u1edf test.mp4", "tiktok.mp4", "short.mp4"))
        row = scan_episodes(self.root, "nua")["muc"][0]
        self.assertEqual(row["video"], str(folder / "Full \u1edf test.mp4"))
        self.assertEqual(set(row["variants"]), {"dai", "nua", "ngan"})
        self.assertEqual(row["variants"]["dai"], str(folder / "[Full] test.mp4"))
        (folder / "Full \u1edf test.mp4").unlink()
        self.assertEqual(scan_episodes(self.root, "nua")["muc"][0]["video"], str(folder / "tiktok.mp4"))
        (folder / "tiktok.mp4").unlink()
        row = scan_episodes(self.root, "nua")["muc"][0]
        self.assertEqual(row["video"], "")
        self.assertEqual(row["trang_thai"], NO_VIDEO)
        self.assertEqual(set(row["variants"]), {"dai", "ngan"})

    def test_fallback_receipt_and_corrupt_metadata(self):
        folder = self.episode(files=("facebook.mp4",))
        (folder / "youtube_upload.json").write_text("{broken", encoding="utf-8")
        (folder / "tiktok_upload.json").write_text("{}", encoding="utf-8")
        result = scan_episodes(self.root)
        self.assertEqual(len(result["muc"]), 1)
        self.assertEqual(result["muc"][0]["trang_thai"], "\u0111\u00e3 \u0111\u0103ng")
        self.assertTrue(result["muc"][0]["hashtag"].startswith("#MimiAudioSo105 "))
        self.assertEqual(len(result["ghi_chu"]), 1)

    def test_repeat_scan_observes_new_files_and_skips_empty_videos(self):
        folder = self.episode(files=())
        rows = scan_episodes(self.root)["muc"]
        self.assertEqual([(row["video"], row["trang_thai"], row["thu_muc"]) for row in rows], [("", NO_VIDEO, str(folder))])
        (folder / "[Full] test.mp4").touch()
        self.assertEqual(scan_episodes(self.root)["muc"][0]["video"], "")
        (folder / "[Full] test.mp4").write_bytes(mp4_bytes(600))
        rows = scan_episodes(self.root)["muc"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["video"], str(folder / "[Full] test.mp4"))
        self.assertEqual(rows[0]["trang_thai"], "cho")

    def test_new_script_folders_are_listed_but_other_folders_need_a_video(self):
        (self.root / "D125 - nguon").mkdir()
        (self.root / "output").mkdir()
        loose = self.root / "khac"
        loose.mkdir()
        (loose / "[Full] khac.mp4").write_bytes(mp4_bytes(600))
        rows = {Path(row["thu_muc"]).name: row for row in scan_episodes(self.root)["muc"]}
        self.assertEqual(set(rows), {"D125 - nguon", "khac"})
        self.assertTrue(rows["D125 - nguon"]["hashtag"].startswith("#MimiAudioSo125 "))
        self.assertEqual(rows["D125 - nguon"]["tieu_de"], "")

    def test_folder_inventory_includes_missing_variants_and_observes_deleted_folders(self):
        folder = self.episode(files=("short.mp4",))
        empty = self.root / "A106"
        empty.mkdir()
        result = scan_episodes(self.root, "dai")
        self.assertEqual([row["video"] for row in result["muc"]], ["", ""])
        self.assertEqual(set(result["folders"]), {str(folder), str(empty)})
        self.assertTrue(result["folders_complete"])
        empty.rmdir()
        self.assertEqual(scan_episodes(self.root)["folders"], [str(folder)])
        with self.assertRaises(FileNotFoundError):
            scan_episodes(self.root / "missing")

    def test_scan_errors_disable_pruning(self):
        self.episode()
        with patch("chay_quet.pick_video", side_effect=PermissionError("unreadable")):
            result = scan_episodes(self.root)
        self.assertFalse(result["folders_complete"])
        self.assertEqual(len(result["folders"]), 1)
        self.assertTrue(result["ghi_chu"])

    def test_horizontal_youtube_mp4_is_the_full_fallback(self):
        """10/12/2026: video dọc tạm tắt → bản Full lấy YOUTUBE.mp4 khi không có [Full]/facebook;
        YOUTUBE_goc.mp4 (không tiếng) không bao giờ được chọn; file dựng dở (không moov) bị bỏ.
        Chạy với myvoice TẮT video dọc (18/12/2026: bật thì chờ bản dọc, xem bài dưới)."""
        folder = self.episode(name="J225 - nguon", files=())
        options = Path(self.temp.name) / "taogiong_options.json"
        options.write_text(json.dumps({"make_video_doc": False}), encoding="utf-8")
        patcher = patch("chay_quet.OPTS_FILE", options)
        patcher.start()
        self.addCleanup(patcher.stop)
        (folder / "YOUTUBE_goc.mp4").write_bytes(mp4_bytes(2700))
        row = scan_episodes(self.root)["muc"][0]
        self.assertEqual(row["video"], "")
        self.assertEqual(row["trang_thai"], NO_VIDEO)
        # đang dựng: có file nhưng chưa đọc được thời lượng → vẫn chưa có video, có ghi chú
        (folder / "YOUTUBE.mp4").write_bytes(b"\x00" * 4096)
        result = scan_episodes(self.root)
        self.assertEqual(result["muc"][0]["video"], "")
        self.assertEqual(result["muc"][0]["trang_thai"], NO_VIDEO)
        self.assertTrue(any("YOUTUBE.mp4" in n and "dựng dở" in n for n in result["ghi_chu"]))
        # dựng xong → bản Full = YOUTUBE.mp4, có thời lượng, trạng thái chờ
        (folder / "YOUTUBE.mp4").write_bytes(mp4_bytes(2700))
        row = scan_episodes(self.root)["muc"][0]
        self.assertEqual(row["video"], str(folder / "YOUTUBE.mp4"))
        self.assertEqual(row["trang_thai"], "cho")
        self.assertEqual(row["variants"], {"dai": str(folder / "YOUTUBE.mp4")})
        self.assertEqual(row["thoi_luong"]["dai"], 2700)
        self.assertEqual(row["tieu_de"], "Truy\u1ec7n Full Ti\u1ebfng Vi\u1ec7t")
        # có bản dọc [Full] thì vẫn ưu tiên bản dọc
        (folder / "[Full] test.mp4").write_bytes(mp4_bytes(2700))
        self.assertEqual(scan_episodes(self.root)["muc"][0]["video"], str(folder / "[Full] test.mp4"))
        # YOUTUBE.mp4 quá 60 phút → không nhận, như bản Full cũ
        (folder / "[Full] test.mp4").unlink()
        (folder / "YOUTUBE.mp4").write_bytes(mp4_bytes(TIKTOK_MAX_SECONDS + 5))
        row = scan_episodes(self.root)["muc"][0]
        self.assertEqual(row["trang_thai"], NO_VIDEO)
        self.assertIn("quá 60 phút", row["ghi_chu"])
        self.assertIn("bỏ qua tập", row["ghi_chu"])

    def test_vertical_on_waits_for_the_vertical_instead_of_youtube_mp4(self):
        """18/12/2026 (user): video dọc bật lại → lấy bản dọc Full; chỉ không có bản dọc mới lấy YOUTUBE.mp4.
        myvoice dựng YOUTUBE.mp4 trước, ~4 phút sau mới có facebook.mp4 → khoảng đó phải CHỜ."""
        folder = self.episode(name="X278 - nguon", files=())
        (folder / "YOUTUBE_goc.mp4").write_bytes(mp4_bytes(1700))
        (folder / "YOUTUBE.mp4").write_bytes(mp4_bytes(1744))
        self.assertTrue(chay_quet.video_doc_dang_bat())  # không có tệp cài đặt → mặc định bật
        row = scan_episodes(self.root)["muc"][0]
        self.assertEqual(row["video"], "")
        self.assertEqual(row["trang_thai"], NO_VIDEO)
        self.assertTrue(row["cho_doc"])
        self.assertIn("chờ video dọc", row["ghi_chu"])
        self.assertEqual(row["variants"], {})
        # facebook.mp4 đang được ffmpeg ghi (chưa có moov) → vẫn chờ, không lùi về bản ngang
        (folder / "facebook.mp4").write_bytes(b"\x00" * 4096)
        result = scan_episodes(self.root)
        self.assertEqual(result["muc"][0]["video"], "")
        self.assertTrue(result["muc"][0]["cho_doc"])
        self.assertIn("dựng dở", result["muc"][0]["ghi_chu"])
        # dựng xong → bản dọc
        (folder / "facebook.mp4").write_bytes(mp4_bytes(1744))
        row = scan_episodes(self.root)["muc"][0]
        self.assertEqual(row["video"], str(folder / "facebook.mp4"))
        self.assertFalse(row["cho_doc"])
        self.assertEqual(row["trang_thai"], "cho")
        # đăng YouTube xong myvoice đổi tên thành "[Full] …" → vẫn là bản dọc
        (folder / "facebook.mp4").rename(folder / "[Full] Chồng Thành Tiên.mp4")
        self.assertEqual(scan_episodes(self.root)["muc"][0]["video"], str(folder / "[Full] Chồng Thành Tiên.mp4"))
        # tập KHÔNG có bản dọc (YOUTUBE.mp4 xong đã quá 60 phút) → mới lấy bản ngang
        (folder / "[Full] Chồng Thành Tiên.mp4").unlink()
        old = time.time() - chay_quet.DOC_WAIT_SECONDS - 60
        os.utime(folder / "YOUTUBE.mp4", (old, old))
        row = scan_episodes(self.root)["muc"][0]
        self.assertEqual(row["video"], str(folder / "YOUTUBE.mp4"))
        self.assertFalse(row["cho_doc"])
        # bản dọc hỏng bỏ lâu (không moov, quá 60 phút) = không có bản dọc → bản ngang
        (folder / "facebook.mp4").write_bytes(b"\x00" * 4096)
        os.utime(folder / "facebook.mp4", (old, old))
        result = scan_episodes(self.root)
        self.assertEqual(result["muc"][0]["video"], str(folder / "YOUTUBE.mp4"))
        self.assertTrue(any("file hỏng" in n for n in result["ghi_chu"]))
        # myvoice tắt video dọc → YOUTUBE.mp4 mới dựng cũng lấy ngay
        (folder / "facebook.mp4").unlink()
        os.utime(folder / "YOUTUBE.mp4")
        self.assertEqual(scan_episodes(self.root, doc_bat=False)["muc"][0]["video"], str(folder / "YOUTUBE.mp4"))
        self.assertEqual(scan_episodes(self.root, doc_bat=True)["muc"][0]["video"], "")

    def test_full_over_an_hour_is_skipped_not_swapped_for_half(self):
        """10/12/2026 (user): tập dài hơn 1 giờ thì bỏ qua, không còn tự rơi sang Nửa video."""
        folder = self.episode(name="K230 - nguon", files=())
        (folder / "[Full] test.mp4").write_bytes(mp4_bytes(TIKTOK_MAX_SECONDS + 60))
        (folder / "Full \u1edf test.mp4").write_bytes(mp4_bytes(1800))
        row = scan_episodes(self.root)["muc"][0]
        self.assertEqual(row["video"], "")
        self.assertEqual(row["trang_thai"], NO_VIDEO)
        self.assertIn("quá 60 phút", row["ghi_chu"])
        self.assertIn("bỏ qua tập", row["ghi_chu"])
        # bản Nửa video vẫn được liệt kê để đổi tay ở menu Phiên bản video
        self.assertEqual(set(row["variants"]), {"nua"})
        self.assertEqual(row["thoi_luong"], {"dai": TIKTOK_MAX_SECONDS + 60, "nua": 1800})
        self.assertEqual(scan_episodes(self.root, "nua")["muc"][0]["video"], str(folder / "Full \u1edf test.mp4"))

    def test_title_prefix_truyen_full(self):
        from chay_quet import tiktok_title
        self.assertEqual(tiktok_title("S\u1ed1 225 | T\u00ean"), "Truy\u1ec7n Full S\u1ed1 225 | T\u00ean")
        self.assertEqual(tiktok_title("Full \u1edf S\u1ed1 225 | T\u00ean"), "Truy\u1ec7n Full S\u1ed1 225 | T\u00ean")
        self.assertEqual(tiktok_title("Truy\u1ec7n Full S\u1ed1 1"), "Truy\u1ec7n Full S\u1ed1 1")
        self.assertEqual(tiktok_title(""), "")

    def test_http_readonly_and_origin_validation(self):
        self.episode()
        server = make_server(self.root, 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/api/scan"
            origin = "chrome-extension://" + "a" * 32
            headers = {"X-Omni": "gptcode-scanner", "Origin": origin}
            with urlopen(Request(url, headers=headers)) as response:
                self.assertEqual(len(json.load(response)["muc"]), 1)
                self.assertEqual(response.headers["Access-Control-Allow-Origin"], origin)
            for bad_headers in ({}, {**headers, "Origin": "https://example.com"}, {**headers, "Host": "evil.example"}):
                with self.assertRaises(HTTPError) as error:
                    urlopen(Request(url, headers=bad_headers))
                self.assertEqual(error.exception.code, 403)
            with self.assertRaises(HTTPError) as error:
                urlopen(Request(url + "?kind=bad", headers=headers))
            self.assertEqual(error.exception.code, 400)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_json_schedule_is_read_on_each_scan_without_writing(self):
        folder = self.episode()
        queue = self.root / "danh_sach.json"
        data = {"khung_gio": "08:00, 20:00", "muc": [
            {"video": str(folder / "old-name.mp4"), "gio_dang": "2026-10-02T20:00", "trang_thai": "loi lich", "ghi_chu": "test note"}]}
        queue.write_text(json.dumps(data), encoding="utf-8")
        original = queue.read_bytes()
        result = scan_payload(self.root, queue_file=queue)
        self.assertEqual(result["schedule"]["khung_gio"], "08:00, 20:00")
        self.assertEqual(result["schedule"]["muc"][0]["trang_thai"], "loi lich")
        self.assertEqual(result["schedule"]["muc"][0]["ghi_chu"], "test note")
        self.assertEqual(result["schedule"]["muc"][0]["gio_dang"], "2026-10-02T20:00")
        self.assertEqual(queue.read_bytes(), original)
        data["muc"][0]["gio_dang"] = "2026-10-03T20:00"
        queue.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(scan_payload(self.root, queue_file=queue)["schedule"]["muc"][0]["gio_dang"], "2026-10-03T20:00")
        queue.write_text("{broken", encoding="utf-8")
        result = scan_payload(self.root, queue_file=queue)
        self.assertIsNone(result["schedule"])
        self.assertEqual(len(result["muc"]), 1)
        self.assertIn("Khong doc duoc lich", result["ghi_chu"][0])

    def test_native_messaging_round_trip_and_errors(self):
        self.episode()
        def ask(request):
            body = json.dumps(request).encode("utf-8")
            out = io.BytesIO()
            self.assertTrue(native_reply(io.BytesIO(struct.pack("@I", len(body)) + body), out, self.root,
                                         self.root / "missing.json"))
            data = out.getvalue()
            self.assertEqual(struct.unpack("@I", data[:4])[0], len(data) - 4)
            return json.loads(data[4:])
        result = ask({"kind": "ngan", "hashtags": "#a"})
        self.assertTrue(result["ok"])
        self.assertTrue(result["muc"][0]["video"].endswith("short.mp4"))
        self.assertEqual(result["muc"][0]["hashtag"], "#MimiAudioSo105 #a")
        self.assertIsNone(result["schedule"])
        self.assertEqual(ask({"kind": "bad"}), {"ok": False, "error": "Loai video phai la dai, nua hoac ngan."})
        self.assertFalse(native_reply(io.BytesIO(b""), io.BytesIO(), self.root))


if __name__ == "__main__":
    unittest.main()
