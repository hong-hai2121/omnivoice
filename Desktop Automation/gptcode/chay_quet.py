"""Read-only local episode scanner for the Chrome extension. Python stdlib only."""

import argparse
import json
import os
import re
import struct
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


ROOT = Path(__file__).resolve().parents[2] / "myvoice" / "k\u1ecbch_b\u1ea3n"
DEFAULT_HASHTAGS = "#truyenaudio #truyenfull #audio #fyp"
PORT = 8771
QUEUE_FILE = Path(__file__).resolve().parent.parent / "danh_sach.json"
# Episode folders are "<letter><number> - <source>"; other folders (output...) are not episodes.
EPISODE_FOLDER = re.compile(r"^[A-Za-z]?(\d+)")
NO_VIDEO = "chưa có video"
KIND_NAMES = {"dai": "Full", "nua": "Nửa video", "ngan": "Short"}
# 10/12/2026: tiêu đề TikTok = "Truyện Full <tiêu đề YouTube>" (trước là "Full ở …").
TITLE_PREFIX = "Truyện Full"
OLD_TITLE_PREFIXES = ("full ở ",)
# TikTok Studio rejects uploads longer than one hour; such files are never offered.
# 10/12/2026: bản được chọn quá 60 phút thì BỎ QUA tập (không còn tự rơi sang Nửa video).
TIKTOK_MAX_SECONDS = 60 * 60
VARIANTS = ("dai", "nua", "ngan")


# 10/12/2026: video dọc tạm tắt (make_video_doc=false) nên tập mới KHÔNG còn "[Full] …" /
# facebook*.mp4; bản Full lấy thêm YOUTUBE.mp4 (video ngang đã đăng YouTube, 16:9, có tiếng).
# KHÔNG lấy YOUTUBE_goc.mp4 (bản gốc không tiếng cho video dọc). ffmpeg ghi thẳng YOUTUBE.mp4
# trong lúc dựng (~40 phút) nên file chưa đọc được thời lượng (moov chưa ghi) = đang dựng → bỏ.
HORIZONTAL_FULL = "YOUTUBE.mp4"
# 18/12/2026: video dọc bật lại. myvoice dựng YOUTUBE.mp4 trước, ~4 phút sau mới có facebook.mp4
# (đăng YouTube xong đổi tên thành "[Full] …"). Quét trong khoảng đó từng lấy nhầm bản ngang
# (hoặc facebook.mp4 đang ghi dở) → bản dọc chưa xong thì CHỜ, chỉ lấy YOUTUBE.mp4 khi tập không có bản dọc:
#   • myvoice đang tắt "make_video_doc" → không chờ;
#   • bật, mà YOUTUBE.mp4 xong đã quá DOC_WAIT_SECONDS vẫn chưa có bản dọc → coi như không có (tập cũ làm lúc
#     tắt video dọc, hoặc lượt dựng dọc hỏng) → lấy bản ngang.
DOC_WAIT_SECONDS = 60 * 60
OPTS_FILE = Path(__file__).resolve().parents[2] / "myvoice" / "taogiong_options.json"


def video_doc_dang_bat(opts_file=None):
    """myvoice có đang dựng video dọc không (make_video_doc; mặc định bật như myvoice)."""
    try:
        data = json.loads(Path(opts_file or OPTS_FILE).read_text(encoding="utf-8-sig"))
        return bool(data.get("make_video_doc", True)) if isinstance(data, dict) else True
    except (OSError, ValueError):
        return True


def pick_video(folder, kind):
    names = sorted(p for p in folder.iterdir() if p.is_file())
    patterns = {
        # Bản dọc đầy đủ thôi; YOUTUBE.mp4 (ngang) do scan_episodes xét sau, chỉ khi không có bản dọc.
        "dai": (("[Full] ", ".mp4"), ("facebook", ".mp4")),
        "nua": (("Full \u1edf ", ".mp4"), ("tiktok", ".mp4")),
        "ngan": (("short.mp4", ""),),
    }[kind]
    for prefix, suffix in patterns:
        for item in names:
            if item.name.startswith(prefix) and item.name.lower().endswith(suffix or prefix.lower()):
                return item
    return None


def is_horizontal_full(path):
    return path is not None and path.name == HORIZONTAL_FULL


def tuoi_file(path, now=None):
    """Số giây từ lần ghi cuối (ffmpeg ghi tới khi xong, nên = thời gian từ lúc dựng xong)."""
    return (time.time() if now is None else now) - path.stat().st_mtime


def hhmm(path):
    return time.strftime("%H:%M %d/%m", time.localtime(path.stat().st_mtime))


def tiktok_title(title):
    """"Truyện Full <tiêu đề YouTube>"; bỏ tiền tố cũ "Full ở " nếu có, không lặp tiền tố mới."""
    title = str(title or "").strip()
    if not title:
        return ""
    low = title.lower()
    for old in OLD_TITLE_PREFIXES:
        if low.startswith(old):
            title = title[len(old):].strip()
            low = title.lower()
            break
    if low.startswith(TITLE_PREFIX.lower()):
        return title
    return f"{TITLE_PREFIX} {title}"


def video_duration(path):
    """Seconds from the MP4 movie header (mvhd); None when unreadable (not MP4, truncated).

    Walks the top-level boxes with seeks, so a multi-gigabyte file costs a few reads.
    """
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            offset = 0
            while offset + 8 <= size:
                handle.seek(offset)
                header = handle.read(8)
                if len(header) < 8:
                    return None
                length, kind = struct.unpack(">I4s", header)
                header_size = 8
                if length == 1:
                    length = struct.unpack(">Q", handle.read(8))[0]
                    header_size = 16
                elif length == 0:
                    length = size - offset
                if length < header_size:
                    return None
                if kind == b"moov":
                    # mvhd is the first child of moov in practice; read more only if needed.
                    body, index = b"", -1
                    for chunk in (64 * 1024, 8 * 1024 * 1024):
                        handle.seek(offset + header_size)
                        body = handle.read(min(length - header_size, chunk))
                        index = body.find(b"mvhd")
                        if index >= 0 or len(body) >= length - header_size:
                            break
                    if index < 0 or index + 36 > len(body):
                        return None
                    version = body[index + 4]
                    if version == 1:
                        scale = struct.unpack(">I", body[index + 24:index + 28])[0]
                        duration = struct.unpack(">Q", body[index + 28:index + 36])[0]
                    else:
                        scale = struct.unpack(">I", body[index + 16:index + 20])[0]
                        duration = struct.unpack(">I", body[index + 20:index + 24])[0]
                    return duration / scale if scale else None
                offset += length
    except (OSError, struct.error):
        return None
    return None


def hms(seconds):
    seconds = int(round(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def scan_episodes(root=ROOT, kind="dai", hashtags=DEFAULT_HASHTAGS, doc_bat=None, now=None):
    if doc_bat is None:
        doc_bat = video_doc_dang_bat()
    if kind not in ("dai", "nua", "ngan"):
        raise ValueError("Loai video phai la dai, nua hoac ngan.")
    # kịch_bản là liên kết sang ổ E (16/12/2026): trả về đường D:\… như cũ để extension nhận ra
    # tập đã có (đã đăng), chỉ dùng đường thật cho phép kiểm 'nằm trong'.
    root, root_that = root.absolute(), root.resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Khong thay thu muc: {root}")
    rows, notes, folders = [], [], []
    folders_complete = True
    for folder in sorted(root.iterdir()):
        try:
            if not folder.is_dir():
                continue
            # Inventory folders even when a video variant is absent or unfinished.
            folders.append(str(folder))
            if not folder.resolve().is_relative_to(root_that):
                continue
            # Every variant once: its file, its length, and whether TikTok would accept it.
            candidates, durations, variants, too_long, cho_doc = {}, {}, {}, {}, {}
            for variant in VARIANTS:
                candidate = pick_video(folder, variant)
                if candidate is not None and (not candidate.resolve().is_relative_to(root_that) or candidate.stat().st_size == 0):
                    candidate = None
                seconds = video_duration(candidate) if candidate is not None else None
                if variant == "dai" and candidate is not None and seconds is None:
                    if tuoi_file(candidate, now) < DOC_WAIT_SECONDS:
                        # Bản dọc đang được ffmpeg ghi (chưa có moov): chờ, KHÔNG lùi về bản ngang.
                        cho_doc[variant] = f"Video d\u1ecdc {candidate.name} \u0111ang d\u1ef1ng d\u1edf, ch\u1edd d\u1ef1ng xong (kh\u00f4ng l\u1ea5y b\u1ea3n ngang YOUTUBE.mp4)"
                        notes.append(f"{folder.name}: {cho_doc[variant]}")
                        continue
                    # Để lâu vẫn không đọc được = file hỏng (lượt dựng bị ngắt) → coi như không có bản dọc.
                    notes.append(f"{folder.name}: {candidate.name} kh\u00f4ng \u0111\u1ecdc \u0111\u01b0\u1ee3c th\u1eddi l\u01b0\u1ee3ng (file h\u1ecfng?), b\u1ecf qua b\u1ea3n d\u1ecdc n\u00e0y")
                    candidate = None
                if variant == "dai" and candidate is None:
                    ngang = folder / HORIZONTAL_FULL
                    if not ngang.is_file() or ngang.stat().st_size == 0 or not ngang.resolve().is_relative_to(root_that):
                        continue
                    seconds = video_duration(ngang)
                    if seconds is None:
                        # YOUTUBE.mp4 đang được ffmpeg ghi (chưa có moov) → chưa phải video xong.
                        notes.append(f"{folder.name}: {ngang.name} \u0111ang d\u1ef1ng d\u1edf (ch\u01b0a \u0111\u1ecdc \u0111\u01b0\u1ee3c th\u1eddi l\u01b0\u1ee3ng), ch\u1edd l\u1ea7n qu\u00e9t sau")
                        continue
                    if doc_bat and tuoi_file(ngang, now) < DOC_WAIT_SECONDS:
                        cho_doc[variant] = (f"\u0110ang ch\u1edd video d\u1ecdc: YOUTUBE.mp4 xong l\u00fac {hhmm(ngang)}, myvoice \u0111ang b\u1eadt video d\u1ecdc "
                                            f"\u2192 ch\u01b0a l\u1ea5y b\u1ea3n ngang (qu\u00e1 {DOC_WAIT_SECONDS // 60} ph\u00fat v\u1eabn kh\u00f4ng c\u00f3 b\u1ea3n d\u1ecdc m\u1edbi l\u1ea5y)")
                        continue
                    candidate = ngang
                if candidate is None:
                    continue
                candidates[variant] = candidate
                if seconds is not None:
                    durations[variant] = int(round(seconds))
                if seconds is not None and seconds > TIKTOK_MAX_SECONDS:
                    too_long[variant] = seconds
                    notes.append(f"{folder.name}: bỏ bản {KIND_NAMES[variant]} dài {hms(seconds)} (quá 60 phút, TikTok không nhận)")
                else:
                    variants[variant] = str(candidate)
            # The wanted kind only; a file over the limit means the episode is skipped (no fallback).
            chosen = kind if kind in variants else None
            video = candidates.get(chosen) if chosen else None
            # New scripts are listed before their video is rendered; other folders need a video.
            if not candidates and not EPISODE_FOLDER.match(folder.name):
                continue
            title, episode = "", ""
            metadata = folder / "youtube_upload.json"
            if metadata.is_file() and metadata.resolve().is_relative_to(root_that):
                try:
                    data = json.loads(metadata.read_text(encoding="utf-8-sig"))
                    if not isinstance(data, dict):
                        raise ValueError("JSON phai la object")
                    title, episode = str(data.get("title") or ""), str(data.get("episode") or "")
                except (OSError, ValueError) as error:
                    notes.append(f"{folder.name}: khong doc duoc youtube_upload.json ({error})")
            if not episode:
                match = EPISODE_FOLDER.match(folder.name)
                episode = match.group(1) if match else ""
            title = tiktok_title(title)
            uploaded = (folder / "tiktok_upload.json").is_file()
            if uploaded:
                status, note = "\u0111\u00e3 \u0111\u0103ng", "Da co bien nhan tiktok_upload.json"
            elif video is None:
                status = NO_VIDEO
                if kind in cho_doc:
                    note = cho_doc[kind]
                elif kind in too_long:
                    note = f"B\u1ea3n {KIND_NAMES[kind]} d\u00e0i {hms(too_long[kind])}, qu\u00e1 60 ph\u00fat TikTok kh\u00f4ng nh\u1ead\u006e \u2192 b\u1ecf qua t\u1ead\u0070"
                else:
                    note = f"Chua co ban {KIND_NAMES[kind]}"
                if variants:
                    note += " (co ban khac, doi o Phien ban video)"
            else:
                status, note = "cho", ""
            rows.append({
                "video": str(video) if video else "", "thu_muc": str(folder), "tieu_de": title,
                "hashtag": ((f"#MimiAudioSo{episode} " if episode else "") + hashtags).strip(),
                "gio_dang": "", "trang_thai": status, "ghi_chu": note,
                "variants": variants, "thoi_luong": durations, "statusOrigin": "receipt" if uploaded else "",
                # Bản dọc sắp có: extension bỏ bản ngang đã lỡ lấy ở lần quét trước (model.mergeScan).
                "cho_doc": kind in cho_doc,
            })
        except OSError as error:
            folders_complete = False
            notes.append(f"{folder.name}: {error}")
    return {"ok": True, "root": str(root), "muc": rows, "ghi_chu": notes,
            "folders": folders, "folders_complete": folders_complete}


def read_schedule(queue_file=QUEUE_FILE):
    data = json.loads(queue_file.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("muc"), list):
        raise ValueError("danh_sach.json phai co danh sach muc")
    return {
        "source": str(queue_file.resolve()), "khung_gio": str(data.get("khung_gio") or ""),
        "muc": [{key: str(row.get(key) or "") for key in
                 ("video", "tieu_de", "hashtag", "gio_dang", "trang_thai", "ghi_chu")}
                for row in data["muc"] if isinstance(row, dict)],
    }


def scan_payload(root=ROOT, kind="dai", hashtags=DEFAULT_HASHTAGS, queue_file=QUEUE_FILE):
    result = scan_episodes(root, kind, hashtags)
    try:
        result["schedule"] = read_schedule(queue_file)
    except (OSError, ValueError) as error:
        result["schedule"] = None
        result["ghi_chu"].append(f"Khong doc duoc lich tu {queue_file}: {error}")
    return result


def make_server(root=ROOT, port=PORT, queue_file=QUEUE_FILE):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def allowed(self):
            origin = self.headers.get("Origin", "")
            return (self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}" and
                    (not origin or re.fullmatch(r"chrome-extension://[a-p]{32}", origin)))

        def reply(self, status, data):
            body = json.dumps(data, ensure_ascii=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            origin = self.headers.get("Origin", "")
            if re.fullmatch(r"chrome-extension://[a-p]{32}", origin):
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Access-Control-Allow-Headers", "X-Omni")
                self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
                self.send_header("Vary", "Origin")
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            self.reply(200 if self.allowed() else 403, {})

        def do_GET(self):
            if not self.allowed() or self.headers.get("X-Omni") != "gptcode-scanner":
                self.reply(403, {"ok": False, "error": "Extension access only"})
                return
            url = urlsplit(self.path)
            if url.path == "/health":
                self.reply(200, {"ok": True, "service": "gptcode-scanner"})
                return
            if url.path != "/api/scan":
                self.reply(404, {"ok": False, "error": "Not found"})
                return
            query = parse_qs(url.query, keep_blank_values=True)
            try:
                result = scan_payload(root, query.get("kind", ["dai"])[0],
                                      query.get("hashtags", [DEFAULT_HASHTAGS])[0][:2000], queue_file)
                self.reply(200, result)
            except (OSError, ValueError) as error:
                self.reply(400, {"ok": False, "error": str(error)})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def native_reply(stdin, stdout, root=ROOT, queue_file=QUEUE_FILE):
    """Answer one Chrome native-messaging request: 4-byte length + JSON in each direction."""
    header = stdin.read(4)
    if len(header) < 4:
        return False
    request = json.loads(stdin.read(struct.unpack("@I", header)[0]).decode("utf-8"))
    try:
        if not isinstance(request, dict):
            raise ValueError("Yeu cau phai la object")
        result = scan_payload(root, str(request.get("kind") or "dai"),
                              str(request.get("hashtags") or DEFAULT_HASHTAGS)[:2000], queue_file)
    except (OSError, ValueError) as error:
        result = {"ok": False, "error": str(error)}
    body = json.dumps(result, ensure_ascii=True).encode("utf-8")
    stdout.write(struct.pack("@I", len(body)) + body)
    stdout.flush()
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--queue", type=Path, default=QUEUE_FILE)
    parser.add_argument("--once", action="store_true", help="Scan once and print JSON")
    parser.add_argument("--native", action="store_true", help="Chrome native messaging host (cai_bo_quet.py)")
    # Chrome appends the caller origin and --parent-window to native hosts.
    args, _chrome_args = parser.parse_known_args()
    if args.native:
        if os.name == "nt":
            import msvcrt
            msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
            msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
        native_reply(sys.stdin.buffer, sys.stdout.buffer, args.root, args.queue)
        return
    if args.once:
        print(json.dumps(scan_payload(args.root, queue_file=args.queue), ensure_ascii=True))
        return
    try:
        server = make_server(args.root, args.port, args.queue)
    except OSError as error:
        raise SystemExit(f"Khong mo duoc cong {args.port}: {error}. Kiem tra tien trinh dang chay.") from error
    print(f"OmniVoice scanner: http://127.0.0.1:{args.port}", flush=True)
    print("Mo extension OmniVoice TikTok. Giu cua so nay chay; Ctrl+C de dung.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
