"""
Dựng video NGANG 1920×1080 theo độ dài audio: ghép clip kho (hoặc video nguồn) phủ KÍN
màn hình. Logo Mimi audio nhỏ góc trên phải ĐÃ BỎ từ 09/12/2026 (DAN_LOGO = False).

Quy trình:
  - Lấy thời lượng từ file audio (kịch_bản/*.wav) làm thời lượng đích.
  - Ghép RANDOM các video trong videongang/ (lặp lại tới khi đủ thời lượng audio). Clip đã
    lên một video thì được đánh dấu "đã lấy" (clip_da_lay.py, 18/11/2026): video sau chỉ bốc
    clip chưa lấy, hết nguồn đang chọn mới reset và lấy lại từ đầu.
  - Phóng to ZOOM rồi cắt về 1920×1080 (phần dư cắt ở mép trên/dưới theo CAT_TREN để bỏ
    phụ đề + watermark cháy sẵn trong clip kho), dán logo, mux audio (-t = độ dài audio).

Bố cục "Ngang A" (08/11/2026, user chọn sau khi xem mockup): bỏ hẳn bộ khung cũ (nền
Khung0 + viền khung1 + lớp trang trí khung2 che mất ~52 % màn hình, video chỉ còn 48 %).
Các PNG trong Backbround/ vẫn để nguyên nhưng không dùng khi dựng nữa.

MODE:
  - "fill" : phóng to + cắt cho video phủ kín màn hình (mặc định).
  - "fit"  : hiện trọn video, dải đen trên/dưới nếu khác tỉ lệ.

Đầu ra:  kịch_bản/<tên_audio>_videodone.mp4 (+ YOUTUBE_goc.mp4 nếu goc_out: cùng hình,
         CHƯA dán logo — bản dọc dùng lại, xem video_doc_khung.py)

Cách dùng:
    python video_khung.py
"""

import json
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps
from scipy import ndimage

import video_bia     # 5 kiểu bìa hai bên khi video nguồn hẹp hơn 16:9 (16/12/2026)
import clip_da_lay   # sổ "clip đã lấy": lần dựng sau không bốc trùng clip các lần trước

# Ép UTF-8 cho stdout/stderr (tránh lỗi gõ tiếng Việt). Dùng reconfigure() để đổi
# encoding TẠI CHỖ — KHÔNG bọc TextIOWrapper mới. Nếu bọc wrapper mới, khi module
# khác (video_doc) cũng bọc lần nữa thì wrapper trung gian mất tham chiếu, bị GC và
# ĐÓNG luôn buffer dùng chung → "I/O operation on closed file" ở lần ghi sau.
for _stream in (sys.stdout, sys.stderr):
    try:
        if _stream is not None:
            _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

BASE_DIR   = Path(__file__).resolve().parent.parent   # myvoice/
BG_DIR     = BASE_DIR / "Backbround"   # bộ khung CŨ (Khung0/khung1/khung2) — không dùng khi dựng nữa
# Logo Mimi audio: dùng chung kho logo của thumbnail (logo.png hồng, logo xanh.png, logo
# tím.png, logo đỏ.png). Mỗi lần dựng chọn NGẪU NHIÊN một màu (random_logo); tên logo ghi
# vào YOUTUBE_goc.json để bản dọc dán logo cùng màu.
# 09/12/2026: KHÔNG dán logo cũ lên video nữa (user: "làm video dài vẫn có logo cũ, bỏ logo cũ
# đi"; thumbnail đã bỏ cùng ngày — dien_tieu_de_thumbnail.DAN_LOGO). Các file logo*.png vẫn để
# nguyên trong kho (thumbnail dùng làm khoá màu). Muốn dán lại thì đặt DAN_LOGO = True.
DAN_LOGO   = False
LOGO_DIR   = BASE_DIR / "YOUTUBE" / "thumbnail"
LOGO_PATTERN = "logo*.png"
VIDEO_DIR  = BASE_DIR / "videongang"   # kho video ngang để ghép random
SCRIPT_DIR = BASE_DIR / "kịch_bản"     # nơi chứa audio + xuất video

# Khung hình xuất cố định 1920×1080 (trước lấy theo kích thước PNG khung).
CANVAS_W, CANVAS_H = 1920, 1080
# Logo góc trên phải: cao LOGO_CAO px, cách mép trên/phải LOGO_LE px (tính theo 1080p).
LOGO_CAO = 150
LOGO_LE  = 36

# Bộ khung cũ — chỉ còn video_khung0_tao.py (vẽ nền Khung0) tham chiếu để ghép ảnh thử.
KHUNG1 = BG_DIR / "khung1.png"
KHUNG2 = BG_DIR / "khung2.png"
K2_LOGO_BOX = (0, 346, 348, 690)

# Ưu tiên GPU (NVIDIA NVENC) để dựng video; tự fallback về CPU (libx264) nếu GPU lỗi.
USE_GPU = True

# Hạ CQ/CRF để ưu tiên chi tiết. File xuất sẽ lớn hơn và dựng chậm hơn một chút so với
# cấu hình mặc định trước đây (CQ 19 / CRF 18).
NVENC_CQ = 16
X264_CRF = 16

MODE  = "fill"      # "fit" hoặc "fill"
# Clip kho videongang/ (và video tải xuống của tập) là video Trung Quốc: PHỤ ĐỀ cháy sẵn ở
# mép dưới (≈ 89–97 % chiều cao) và watermark bilibili góc trên (≈ 1–7 %, trái hoặc phải vì có
# clip lật gương). Ô ✂ "Che chữ Trung" (che_chu, mặc định TẮT — user chốt 08/11/2026 "không
# cần che… mặc định không check"): BẬT → CẮT BỎ mép trên CAT_TREN_MIN + mép dưới CAT_DUOI_MIN
# (tỉ lệ chiều cao clip), phần thiếu lót DẢI ĐEN trên/dưới (letterbox); TẮT → giữ nguyên khung
# hình gốc. Không phóng to ở cả hai: clip kho vốn là video điện thoại đã nén lại, phóng 1,27–1,3×
# để phủ kín màn hình là thấy mờ (user chê). Zoom chỉ còn ở ô 🎞 video nguồn (người dùng tự
# chọn; phóng bằng lanczos + làm nét nhẹ LAM_NET); zoom ≥ ZOOM_MIN ≈ 1,27 thì hết dải đen.
# Đo 08/11/2026 trên 16 clip mẫu của 3 kho (nauan / vlog / thiennhien); bản khung cũ dùng
# ZOOM 1.25 cắt giữa, viền chấm khung1 che nốt vệt chữ.
CAT_TREN_MIN = 0.08
CAT_DUOI_MIN = 0.13
ZOOM_MIN = 1.0 / (1.0 - CAT_TREN_MIN - CAT_DUOI_MIN)       # mức phóng đủ che không cần dải đen
CAT_TREN = CAT_TREN_MIN / (CAT_TREN_MIN + CAT_DUOI_MIN)   # phần dư cắt ở mép trên (≈ 38 %)
ZOOM  = 1.0            # kho clip: KHÔNG phóng (1:1) → dải đen ≈ 113 px mỗi đầu ở 1080p
LAM_NET = 0.7          # unsharp luma amount khi có phóng (0 = tắt); 1:1 không làm nét
# Logo: nằm gọn TRONG dải đen dưới (bên phải) khi dải đủ cao (≥ LOGO_THANH_MIN px) để không
# che hình; dải thấp hơn (có phóng) thì về góc trên phải như bố cục không dải.
LOGO_THANH_MIN = 90
LOGO_THANH_LE = 8      # lề trên/dưới của logo trong dải đen
# 🎞 Video nguồn (24/10/2026, build_video(source_video=…)): MỘT video — video tải
# xuống của tập — thay kho clip. Thời lượng được kéo/nén (setpts) cho khớp audio vì
# lời đọc là bản dịch của chính video đó; kẹp trong [KEO_MIN, KEO_MAX] để hình không
# giật (quá chậm) hay lướt (quá nhanh) — lệch hơn thì -stream_loop/-t lặp hoặc cắt.
NGUON_FPS = 30              # ép fps sau khi kéo thời lượng (chậm → lặp khung, nhanh → bỏ bớt)
KEO_MIN, KEO_MAX = 0.5, 2.0
# 🎞 Video nguồn HẸP hơn 16:9 (4:3, 1:1, dọc — 09/12/2026, user: "video gốc nằm ở giữa, 2 bên
# thiếu để đủ 16:9 thì che mờ: phát video gốc phóng to chiều ngang"): KHÔNG cắt mép trên/dưới
# như fill (mất hình dán 🎛 đặt ở mép, khác hẳn khung xem trước) mà giữ TRỌN chiều cao ở giữa,
# hai bên là chính video phóng kín khung rồi làm mờ + tối (cùng tông bản dọc video_doc_khung).
NEN_MO_HEP = 0.02           # w/h nhỏ hơn 16/9 quá ngần này → dùng nền mờ
NEN_MO_SIGMA = 24           # gblur sigma của nền (tính theo khung đầy đủ)
NEN_MO_CHIA = 6             # làm mờ ở khung nhỏ 1/6 rồi phóng lên (17/12/2026): hình như cũ, hết chậm 5 lần
NEN_MO_TOI = -0.12          # eq brightness của nền (≈ tối 35 %)
# 🎞 BÌA HAI BÊN (12/12/2026 cho nguồn dọc; 16/12/2026 cho MỌI nguồn hẹp hơn 16:9 — user: "random
# các kiểu, bỏ số 0 mặc định"): giữ trọn video ở giữa, hai bên là một trong 5 kiểu bìa kênh
# (scripts/video_bia.py, kiểu theo số tập). Kiểu không có nền riêng thì lót chính video làm mờ.
# Nguồn DỌC chuẩn (w/h ≤ BIA_DOC_TI_LE): ô video NỞ theo mức phóng (9:16: 100 % → 608, 115 % → 698 px)
# nhưng không quá BIA_DOC_O_MAX, phần thừa trên/dưới bị cắt. Nguồn khác: ô rộng bằng hình đã phóng.
# Phóng tới mức hai bên không còn chỗ → video phủ kín như thường (loc_nen_mo).
BIA_DOC_TI_LE = 0.8
BIA_DOC_O_MAX = 864                 # ô video nguồn dọc rộng nhất (w/h 0,8)

# GUI chạy bằng pythonw.exe (không có console), nên MỖI lần gọi ffmpeg/ffprobe
# Windows phải cấp một cửa sổ console mới → màn hình NHẤP NHÁY liên tục khi quét
# hàng trăm clip, và thỉnh thoảng ffprobe trả stdout RỖNG/CỤT do console + pipe
# bị dựng/huỷ dồn dập → json.loads() nổ ("Expecting value: line 1 column 1").
# CREATE_NO_WINDOW: chạy hẳn không console → hết nhấp nháy, hết cả lỗi kèm theo.
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

# Cache thời lượng clip: kho videodoc/ có vài trăm file, dựng video nào cũng ffprobe
# lại từ đầu (mỗi file 1 tiến trình). Nhớ theo (kích thước, mtime) nên file sửa/đổi
# là tự probe lại; lần dựng sau gần như không phải gọi ffprobe nữa.
PROBE_CACHE_FILE = Path(__file__).resolve().parent / "probe_cache.json"
_probe_cache: dict | None = None
# Cache cỡ khung (rộng, cao) clip kho (13/12/2026) — file riêng để không đổi định dạng
# probe_cache.json mà chỗ khác đang đọc. Dùng để BỎ clip DỌC khỏi kho video ngang.
WH_CACHE_FILE = PROBE_CACHE_FILE.with_name("clip_kichthuoc_cache.json")
_wh_cache: dict | None = None

# 🧯 Canh bộ nhớ ffmpeg (13/12/2026): ngày 13/12 ba lượt dựng phình tới ~70 GB (kho ngang
# lẫn clip dọc + ghép outro) → Windows hết bộ nhớ ảo, ffmpeg chết sau 10–20 phút, log chỉ
# ghi "GPU lỗi". Dựng bình thường chỉ ~2 GB → vượt ngưỡng này là hỏng chắc, dừng ngay.
FFMPEG_MEM_GB_MIN = 8.0          # ngưỡng tối thiểu (GB)
FFMPEG_MEM_TI_LE = 0.4           # hoặc 40% RAM máy, lấy số lớn hơn
PHINH_BO_NHO = "ffmpeg phình bộ nhớ"   # dấu trong err_tail: lỗi này CPU cũng hỏng, khỏi thử lại


def _run(cmd, **kw):
    """subprocess.run cho ffmpeg/ffprobe — luôn KHÔNG bật cửa sổ console."""
    kw.setdefault("capture_output", True)
    kw.setdefault("text", True)
    kw.setdefault("encoding", "utf-8")
    kw.setdefault("errors", "replace")
    return subprocess.run(cmd, creationflags=CREATE_NO_WINDOW, **kw)


_nvenc_cached: bool | None = None


def has_nvenc() -> bool:
    """Kiểm tra ffmpeg có encoder h264_nvenc hay không (hỏi 1 lần rồi nhớ)."""
    global _nvenc_cached
    if _nvenc_cached is None:
        r = _run(["ffmpeg", "-hide_banner", "-encoders"])
        _nvenc_cached = r.returncode == 0 and "h264_nvenc" in (r.stdout or "")
    return _nvenc_cached


def run_ffmpeg_progress(cmd, total_dur: float, log=print, label: str = "Dựng video",
                        progress=None):
    """Chạy ffmpeg và báo % theo thời lượng đích nhờ -progress.

    KHÔNG làm chậm render: ffmpeg vẫn mã hóa như cũ, ta chỉ đọc dòng tiến trình
    nó in ra (out_time_us, speed) rồi cập nhật mỗi ~2s. stderr ghi ra file tạm để
    vừa tránh nghẽn pipe (deadlock), vừa lấy được thông báo lỗi khi ffmpeg thất bại.

    progress: hàm tùy chọn nhận (pct, cur, total, speed) để cập nhật THANH tiến
              trình trên GUI. Khi được truyền, KHÔNG ghi dòng % ra log nữa (tiến
              trình hiện bằng thanh chứ không spam nhật ký), và cập nhật dày hơn
              (~0.5s) cho thanh chạy mượt.

    Trả về (returncode, stderr_tail).
    """
    # Chèn -progress pipe:1 -nostats ngay sau 'ffmpeg' để nhận tiến trình qua stdout.
    cmd = [cmd[0], "-progress", "pipe:1", "-nostats", *cmd[1:]]
    err_path = Path(tempfile.gettempdir()) / "ffmpeg_progress_err.log"
    cur, speed, last = 0.0, "?", 0.0
    interval = 0.5 if progress is not None else 2.0   # thanh GUI cập nhật mượt hơn log
    with open(err_path, "w", encoding="utf-8", errors="replace") as ef:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=ef,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
            creationflags=CREATE_NO_WINDOW,
        )
        phinh = _canh_bo_nho(proc)
        for line in proc.stdout:
            line = line.strip()
            if line.startswith("out_time_us="):
                try:
                    cur = max(0, int(line.split("=", 1)[1])) / 1_000_000
                except ValueError:
                    pass
            elif line.startswith("speed="):
                speed = line.split("=", 1)[1]
            elif line.startswith("progress="):
                now = time.monotonic()
                done = line.endswith("end")
                if done or now - last >= interval:
                    last = now
                    pct = min(100.0, cur / total_dur * 100) if total_dur > 0 else 0.0
                    if progress is not None:
                        progress(pct, cur, total_dur, speed)   # → thanh tiến trình GUI
                    else:
                        log(f"  {label}: {pct:5.1f}%  ({cur:.0f}/{total_dur:.0f}s, tốc độ {speed})")
        proc.wait()
    try:
        tail = err_path.read_text(encoding="utf-8", errors="replace")[-1000:]
    except OSError:
        tail = ""
    try:
        err_path.unlink(missing_ok=True)
    except OSError:
        pass
    if phinh:
        tail = (f"{PHINH_BO_NHO}: chiếm {phinh['gb']:.1f} GB (ngưỡng {phinh['nguong']:.1f} GB) "
                f"lúc đang ở {cur:.0f}/{total_dur:.0f}s → đã dừng ffmpeg.\n" + tail)
        return (proc.returncode or 1), tail
    return proc.returncode, tail


def _canh_bo_nho(proc) -> dict:
    """Luồng nền canh bộ nhớ riêng của tiến trình ffmpeg: vượt ngưỡng → kill, ghi
    {'gb', 'nguong'} vào dict trả về (rỗng = bình thường). Không có psutil → bỏ qua."""
    ket = {}
    try:
        import psutil
        ps = psutil.Process(proc.pid)
        nguong = max(FFMPEG_MEM_GB_MIN, psutil.virtual_memory().total / 2**30 * FFMPEG_MEM_TI_LE)
    except Exception:
        return ket

    def canh():
        while proc.poll() is None:
            try:
                mi = ps.memory_info()
                gb = getattr(mi, "private", 0) or mi.rss
                gb /= 2**30
            except Exception:
                return
            if gb > nguong:
                ket.update(gb=gb, nguong=nguong)
                try:
                    proc.kill()
                except OSError:
                    pass
                return
            time.sleep(3)

    import threading
    threading.Thread(target=canh, daemon=True).start()
    return ket


def _ffprobe_json(args, path: Path, tries: int = 3):
    """Chạy ffprobe -of json và trả về dict — thử lại nếu đầu ra hỏng.

    ffprobe thỉnh thoảng trả stdout RỖNG hoặc CỤT (vd chỉ '{\\n') khi bị gọi dồn
    dập hàng trăm lần từ GUI, hoặc khi file đang bị chương trình khác giữ. Trước
    đây json.loads() nổ thẳng ra ngoài với thông báo khó hiểu ("Expecting value:
    line 1 column 1") và giết cả lượt dựng. Nay: thử lại vài lần rồi mới báo lỗi
    NÊU RÕ TÊN FILE.
    """
    def _why(stderr: str, fallback: str) -> str:
        """Gọn stderr nhiều dòng của ffprobe thành 1 dòng ngắn để ghi log."""
        lines = [ln.strip() for ln in (stderr or "").splitlines() if ln.strip()]
        # Dòng cuối là thông báo dễ hiểu nhất ("Invalid data found...", "No such file...");
        # bỏ tiền tố đường dẫn dài cho gọn.
        msg = lines[-1].split(": ", 1)[-1] if lines else fallback
        return msg[:120]

    last = ""
    for attempt in range(tries):
        r = _run(["ffprobe", "-v", "error", *args, "-of", "json", str(path)])
        out = (r.stdout or "").strip()
        try:
            data = json.loads(out)
        except json.JSONDecodeError:
            # Đầu ra rỗng/cụt → gần như chắc chắn là lỗi tạm thời, thử lại.
            last = _why(r.stderr, f"ffprobe trả về dữ liệu hỏng ({out[:40]!r})")
        else:
            if data:
                return data
            # {} = ffprobe không đọc được file (hỏng / đang bị khoá / thiếu quyền).
            last = _why(r.stderr, "ffprobe không đọc được file")
        if attempt < tries - 1:
            time.sleep(0.2 * (attempt + 1))
    raise RuntimeError(f"Không đọc được {path.name}: {last}")


def get_duration(path: Path, tries: int = 3) -> float:
    path = Path(path)
    data = _ffprobe_json(["-show_entries", "format=duration"], path, tries=tries)
    try:
        return float(data["format"]["duration"])
    except (KeyError, TypeError, ValueError):
        raise RuntimeError(f"File không có thời lượng hợp lệ: {path.name}") from None


def get_resolution(path: Path) -> tuple[int, int]:
    """Lấy (width, height) của luồng video đầu tiên bằng ffprobe."""
    path = Path(path)
    data = _ffprobe_json(
        ["-select_streams", "v:0", "-show_entries", "stream=width,height"], path)
    try:
        s = data["streams"][0]
        return int(s["width"]), int(s["height"])
    except (KeyError, IndexError, TypeError, ValueError):
        raise RuntimeError(f"File không có luồng video hợp lệ: {path.name}") from None


# Dưới cỡ này thì chắc chắn không phải video đầy đủ (vài giây 1080p đã hơn 1 MB).
VIDEO_MIN_BYTES = 200_000


def video_hop_le(path) -> bool:
    """File video DÙNG ĐƯỢC: tồn tại, không quá nhỏ và ffprobe đọc ra thời lượng > 1 s.

    ffmpeg bị ngắt giữa chừng (máy sập, card TDR, NVENC chết, Dừng hàng đợi) để lại file mp4
    CỤT không có moov → ffprobe đọc không ra. Trước 09/11/2026 mọi chỗ chỉ hỏi `exists()` nên
    file cụt được coi là "đã có": ⏩ không dựng lại mà đem đăng YouTube/Facebook luôn. Nay
    folder_steps (web), skip_existing (các bộ dựng) đều hỏi hàm này. Thời lượng lấy qua
    probe_durations (cache theo size + mtime) nên file tốt chỉ probe một lần."""
    try:
        p = Path(path)
        if not p.is_file() or p.stat().st_size < VIDEO_MIN_BYTES:
            return False
        # tries=1: file hỏng thì khỏi thử lại 3 lần (bảng tập hỏi hàm này mỗi lần vẽ).
        dur = probe_durations([p], log=lambda *_: None, tries=1).get(p)
        return dur is not None and dur > 1.0
    except Exception:
        return False


def xoa_video_cut(*paths, log=print, can_dai=None) -> None:
    """Xoá file video ffmpeg vừa dựng DỞ (mã lỗi ≠ 0) để lượt sau dựng lại từ đầu thay vì
    thấy file "đã có". Chỉ xoá file nhỏ/không đọc được (video_hop_le False) — file lành lặn
    (vd lỗi ở bước mux cuối mà ffmpeg vẫn ghi xong) thì để nguyên.

    can_dai (13/12/2026): dict {đường dẫn: số giây đáng lẽ phải có}. File đọc được nhưng
    NGẮN hơn mức đó quá 2s cũng là file cụt → xoá (ca tập 243/250: ffmpeg chết giữa chừng
    để lại video 23 phút thay vì 27,5 phút, vẫn được đăng YouTube)."""
    can_dai = {str(Path(k)): v for k, v in (can_dai or {}).items()}
    for p in paths:
        if p is None:
            continue
        try:
            p = Path(p)
            cut = p.exists() and not video_hop_le(p)
            can = can_dai.get(str(p))
            if p.exists() and not cut and can:
                try:
                    cut = get_duration(p, tries=1) < float(can) - 2.0
                except Exception:
                    cut = True
            if cut:
                p.unlink()
                log(f"🧹 Xoá file video dựng dở: {p.name}")
        except OSError as e:
            log(f"[Cảnh báo] Không xoá được file dựng dở {p}: {e}")


def probe_durations(videos, log=print, tries: int = 3) -> dict:
    """Thời lượng của cả kho clip — có cache, và BỎ QUA clip lỗi thay vì chết cả lượt.

    Trước đây đây là chỗ hay hỏng nhất: mỗi clip một tiến trình ffprobe (kho
    videodoc/ có hơn 200 clip → hơn 200 cửa sổ console nhấp nháy), và chỉ cần MỘT
    lần ffprobe trả đầu ra hỏng là cả video rớt. Nay chỉ probe clip nào chưa có
    trong cache (hoặc đã đổi kích thước/ngày sửa), và clip nào đọc không được thì
    ghi cảnh báo rồi bỏ qua — miễn còn clip dùng được là vẫn dựng.
    """
    global _probe_cache
    if _probe_cache is None:
        try:
            _probe_cache = json.loads(PROBE_CACHE_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError):
            _probe_cache = {}     # cache hỏng/chưa có → dựng lại từ đầu, không sao

    durations, bad, added = {}, [], 0
    for v in videos:
        try:
            st = v.stat()
            key = str(v.resolve())
            sig = [st.st_size, st.st_mtime_ns]
            hit = _probe_cache.get(key)
            if isinstance(hit, list) and len(hit) == 3 and hit[:2] == sig:
                durations[v] = float(hit[2])
                continue
            dur = get_duration(v, tries=tries)
            _probe_cache[key] = [*sig, dur]
            durations[v] = dur
            added += 1
        except (OSError, RuntimeError) as e:
            bad.append(f"{v.name} ({e})")

    if bad:
        log(f"[Cảnh báo] Bỏ qua {len(bad)} clip không đọc được: {', '.join(bad[:5])}"
            + (" ..." if len(bad) > 5 else ""))
    if added:
        try:
            PROBE_CACHE_FILE.write_text(
                json.dumps(_probe_cache, ensure_ascii=False), encoding="utf-8")
        except OSError as e:
            # Không ghi được cache thì thôi, lần sau probe lại — nhưng vẫn báo một
            # dòng, kẻo mỗi lần chạy đều probe lại từ đầu mà không hiểu vì sao chậm.
            log(f"[Cảnh báo] Không lưu được cache thời lượng clip: {e}")
    return durations


def find_audio() -> Path:
    """Tìm file wav (ưu tiên output.wav) trong kịch_bản/output/ rồi tới kịch_bản/."""
    search_dirs = [SCRIPT_DIR / "output", SCRIPT_DIR]
    for d in search_dirs:
        if (d / "output.wav").exists():
            return d / "output.wav"
    for d in search_dirs:
        wavs = sorted(d.glob("*.wav"))
        if wavs:
            return wavs[0]
    print(f"[LỖI] Không tìm thấy file .wav nào trong: {SCRIPT_DIR/'output'} hoặc {SCRIPT_DIR}")
    sys.exit(1)


def ti_le_keo(video_dur: float, audio_dur: float) -> float:
    """Hệ số setpts để video nguồn dài bằng audio (= audio/video), kẹp [KEO_MIN,
    KEO_MAX]. Thiếu/0 số đo → 1.0 (giữ nguyên tốc độ)."""
    try:
        video_dur, audio_dur = float(video_dur), float(audio_dur)
    except (TypeError, ValueError):
        return 1.0
    if video_dur <= 0 or audio_dur <= 0:
        return 1.0
    return max(KEO_MIN, min(audio_dur / video_dur, KEO_MAX))


def build_playlist(videos, durations, target):
    """
    Trả về (danh sách video theo thứ tự ngẫu nhiên có lặp, tổng thời lượng).
    Xáo trộn rồi lấy lần lượt; hết thì xáo lại — đảm bảo tổng >= target.

    Bản KHÔNG nhớ (mỗi lần gọi bốc lại từ cả kho). Dựng video thật đi qua
    clip_da_lay.chon_co_nho (18/11/2026): bỏ qua clip đã lấy ở các lần dựng trước.
    """
    seq, total, _moi, _so_reset = clip_da_lay.chon(videos, durations, target)
    return seq, total


def loc_phu_kin(cw: int, ch: int, zoom: float, che: bool = False) -> tuple[str, float, int]:
    """Chuỗi filter ffmpeg đặt video vào khung cw×ch KHÔNG phóng quá `zoom` (1.0 = giữ 1:1):
    phóng `zoom` lần (lanczos + làm nét nhẹ nếu > 1) → che=True thì bỏ mép trên CAT_TREN_MIN,
    mép dưới CAT_DUOI_MIN (watermark + phụ đề cháy sẵn; phần dư khi phóng chia CAT_TREN ở
    trên), che=False thì không cắt mép (phần dư khi phóng cắt giữa) → ngang cắt giữa cho vừa
    cw → phần thiếu lót dải đen trên/dưới (pad). Phóng ≥ ZOOM_MIN (che) hay ≥ 1 (không che)
    thì vừa khít, hết dải đen. Trả về (filter, zoom thực, chiều cao dải đen mỗi đầu ≈ px, 16:9)."""
    z = max(1.0, float(zoom))
    zw, zh = round(cw * z), round(ch * z)
    tren = CAT_TREN_MIN if che else 0.0
    con = (1.0 - CAT_TREN_MIN - CAT_DUOI_MIN) if che else 1.0
    chia = CAT_TREN if che else 0.5
    net = f",unsharp=5:5:{LAM_NET:g}:5:5:0" if (LAM_NET > 0 and z > 1.0) else ""
    f = (f"scale={zw}:{zh}:force_original_aspect_ratio=increase:flags=lanczos,"
         f"crop=min(iw\\,{cw}):min(ih*{con:.4f}\\,{ch}):(iw-ow)/2:"
         f"ih*{tren:g}+(ih*{con:.4f}-oh)*{chia:.4f}{net},"
         f"pad={cw}:{ch}:(ow-iw)/2:(oh-ih)/2:black")
    thanh = int(max(0.0, (ch - min(ch, zh * con)) / 2))
    return f, z, thanh


def nguon_hep(w: int, h: int, cw: int = CANVAS_W, ch: int = CANVAS_H) -> bool:
    """Video nguồn hẹp hơn khung 16:9 (4:3, 1:1, dọc) → giữ trọn ở giữa, hai bên là bìa."""
    try:
        return w > 0 and h > 0 and (w / h) < (cw / ch) - NEN_MO_HEP
    except (TypeError, ZeroDivisionError):
        return False


def _nen_mo(cw: int, ch: int) -> str:
    """Filter biến video thành nền: phóng kín khung cw×ch (cắt giữa), làm mờ, tối bớt. Làm ở khung
    nhỏ rồi phóng lên: gblur cỡ 1920×1080 chạy CPU kéo cả bước dựng chậm ~5 lần (tập 259, 261)."""
    w, h = (max(2, round(x / NEN_MO_CHIA / 2) * 2) for x in (cw, ch))
    return (f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=area,crop={w}:{h},"
            f"gblur=sigma={NEN_MO_SIGMA / NEN_MO_CHIA:g},eq=brightness={NEN_MO_TOI}:saturation=0.9,"
            f"scale={cw}:{ch}:flags=bilinear")


def loc_nen_mo(cw: int, ch: int, zoom: float, che: bool = False) -> tuple[str, float, int]:
    """Chuỗi filter đặt video nguồn HẸP vào khung cw×ch kiểu NỀN MỜ (09/12/2026): nền = chính
    video phóng kín khung (cắt giữa) + gblur + tối; giữa = video giữ trọn chiều cao (che=True thì
    bỏ mép trên CAT_TREN_MIN / dưới CAT_DUOI_MIN trước), phóng `zoom` lần quanh tâm rồi cắt vừa
    khung — đúng như khung 🎛 xem trước mô phỏng (lớp phóng scale(k) quanh tâm, clip theo khung).
    Dùng như loc_phu_kin: nối ngay sau nhãn vào, kết thúc bằng overlay (thêm ",setsar=1" sau).
    Trả về (filter, zoom thực, 0 — không có dải đen nên logo ở góc trên phải)."""
    z = max(1.0, float(zoom))
    net = f",unsharp=5:5:{LAM_NET:g}:5:5:0" if (LAM_NET > 0 and z > 1.0) else ""
    cat = (f"crop=iw:ih*{(1.0 - CAT_TREN_MIN - CAT_DUOI_MIN):.4f}:0:ih*{CAT_TREN_MIN:g},"
           if che else "")
    f = (f"split[nm1][nm2];"
         f"[nm1]{_nen_mo(cw, ch)}[nen];"
         f"[nm2]{cat}scale=-2:{round(ch * z)}:flags=lanczos{net},"
         f"crop=min(iw\\,{cw}):min(ih\\,{ch})[giua];"
         f"[nen][giua]overlay=(W-w)/2:(H-h)/2:shortest=0")
    return f, z, 0


def nguon_doc(w: int, h: int) -> bool:
    """Video nguồn DỌC chuẩn (w/h ≤ BIA_DOC_TI_LE) → ô video nở theo mức phóng, có trần."""
    return w > 0 and h > 0 and w / h <= BIA_DOC_TI_LE


def o_bia_doc(w: int, h: int, zoom: float = 1.0, ch: int = CANVAS_H, che: bool = False,
              cw: int = CANVAS_W) -> int:
    """Bề rộng ô video (chẵn) giữa hai bìa: video w×h kín chiều cao rồi phóng `zoom` lần. Nguồn dọc
    không quá BIA_DOC_O_MAX; nguồn khác thì che=True làm hình rộng thêm (đã bỏ mép trên/dưới)."""
    doc = nguon_doc(w, h)
    if che and not doc:
        h *= 1.0 - CAT_TREN_MIN - CAT_DUOI_MIN
    return min(BIA_DOC_O_MAX if doc else cw, int(ch * w / h * max(1.0, float(zoom or 1)) / 2 + 0.5) * 2)


def loc_bia_doc(cw: int, ch: int, w: int, h: int, zoom: float, o: int,
                che: bool = False, lot_mo: bool = False) -> tuple[str, float, int]:
    """Chuỗi filter đặt video w×h kín ô o×ch giữa khung cw×ch (bìa PNG dán đè sau, ở lớp logo).
    zoom 1.0 = vừa trọn chiều cao; phóng thì cắt giữa theo ô. che=True bỏ mép trên CAT_TREN_MIN /
    dưới CAT_DUOI_MIN trước. Hai bên để đen (bìa che kín), lot_mo=True thì lót chính video làm mờ.
    Trả về (filter, mức phóng, 0)."""
    cat = ""
    if che:
        con = 1.0 - CAT_TREN_MIN - CAT_DUOI_MIN
        cat, h = f"crop=iw:ih*{con:.4f}:0:ih*{CAT_TREN_MIN:g},", h * con
    k = max(1.0, float(zoom), o / (ch * w / h))
    vw = max(o, round(ch * w / h * k / 2) * 2)
    vh = max(ch, round(ch * k / 2) * 2)
    net = f",unsharp=5:5:{LAM_NET:g}:5:5:0" if (LAM_NET > 0 and vw > w) else ""
    giua = f"{cat}scale={vw}:{vh}:flags=lanczos{net},crop={o}:{ch}"
    if lot_mo:
        return (f"split[nm1][nm2];[nm1]{_nen_mo(cw, ch)}[nen];[nm2]{giua}[giua];"
                f"[nen][giua]overlay=(W-w)/2:0:shortest=0"), k, 0
    return f"{giua},pad={cw}:{ch}:(ow-iw)/2:0:black", k, 0


def chuan_sticker(hd):
    """(png, x, y, w) bất kỳ → (Path, x, y, w) hợp lệ (file có, w ≥ 8, chẵn) hay None."""
    try:
        p, x, y, w = hd
        p = Path(p)
        x, y, w = int(float(x)), int(float(y)), int(float(w))
    except (TypeError, ValueError):
        return None
    if w < 8 or not p.is_file():
        return None
    return (p, max(0, x), max(0, y), max(2, w // 2 * 2))


def loc_nguon(lat: bool, keo: float, hd=None, vi_hd=None) -> str:
    """Chuỗi filter_complex cho VIDEO NGUỒN (🎞): [0:v] → [hflip] → [🏷 hình dán] → setpts
    (kéo thời lượng) → fps → [nguon]. hd = (png, x, y, w) đã chuẩn (chuan_sticker) và vi_hd =
    chỉ số input của PNG; thiếu một trong hai → không dán."""
    dau = "[0:v]" + ("hflip," if lat else "")
    duoi = f"setpts=PTS*{keo:.6f},fps={NGUON_FPS}[nguon];"
    if hd and vi_hd is not None:
        _p, hx, hy, hw = hd
        return (f"{dau}null[ng0];"
                f"[{vi_hd}:v]scale={hw}:-1:flags=lanczos[hd];"
                f"[ng0][hd]overlay={hx}:{hy}:format=auto[ng1];"
                f"[ng1]{duoi}")
    return dau + duoi


def list_logos() -> list[Path]:
    """Các logo Mimi audio trong kho thumbnail (logo.png, logo xanh.png, logo tím.png, ...)."""
    return sorted(LOGO_DIR.glob(LOGO_PATTERN), key=lambda p: p.name.casefold())


def random_logo() -> Path:
    """Chọn ngẫu nhiên một màu logo cho tập; kho trống → logo.png."""
    logos = list_logos()
    return random.choice(logos) if logos else LOGO_DIR / "logo.png"


def lop_logo(size: tuple[int, int], logo_path: Path | None, out_path: Path,
             thanh_duoi: int = 0) -> tuple[Path, bool, str]:
    """Vẽ lớp phủ trong suốt cw×ch chỉ có logo nhỏ → PNG tạm.

    thanh_duoi = chiều cao dải đen dưới (px). Đủ cao (≥ LOGO_THANH_MIN) → logo nằm gọn trong
    dải, bên phải, cao thanh − 2·LOGO_THANH_LE (không che hình). Không thì logo góc trên phải,
    cao LOGO_CAO px (theo 1080p), cách mép LOGO_LE px. Logo cắt sát phần có hình. Không có
    file logo → lớp trong suốt rỗng (dựng không logo) để filter graph của ffmpeg giữ nguyên số
    input. Trả về (đường dẫn PNG, có_logo, vị trí "dải dưới" | "góc trên phải").
    """
    cw, ch = size
    layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    co_logo = bool(logo_path and Path(logo_path).exists())
    k = ch / 1080
    trong_thanh = thanh_duoi >= round(LOGO_THANH_MIN * k)
    vi_tri = "dải dưới" if trong_thanh else "góc trên phải"
    if co_logo:
        logo = Image.open(logo_path).convert("RGBA")
        bbox = logo.getchannel("A").point(lambda a: 255 if a > 32 else 0).getbbox()
        if bbox:
            logo = logo.crop(bbox)
        le = round(LOGO_LE * k)
        if trong_thanh:
            cao = max(2, thanh_duoi - 2 * round(LOGO_THANH_LE * k))
            logo = ImageOps.contain(logo, (cao * 3, cao), method=Image.Resampling.LANCZOS)
            y = ch - thanh_duoi + (thanh_duoi - logo.height) // 2
        else:
            cao = max(2, round(LOGO_CAO * k))
            logo = ImageOps.contain(logo, (cao * 3, cao), method=Image.Resampling.LANCZOS)
            y = le
        layer.alpha_composite(logo, (cw - le - logo.width, y))
    out_path = Path(out_path)
    layer.save(out_path)
    return out_path, co_logo, vi_tri


# ── Bộ khung CŨ (trước 08/11/2026) ─────────────────────────────────────────────
# Chỉ còn video_khung0_tao.py (vẽ nền Khung0) gọi hai hàm này để ghép ảnh thử; dựng video
# không dùng nữa.
def paste_logo(layer: Image.Image, logo_path: Path) -> Image.Image:
    """Dán logo (cắt sát phần có hình) vào K2_LOGO_BOX, tỉ lệ theo kích thước layer."""
    if not logo_path.exists():
        return layer
    logo = Image.open(logo_path).convert("RGBA")
    bbox = logo.getchannel("A").point(lambda a: 255 if a > 32 else 0).getbbox()
    if bbox:
        logo = logo.crop(bbox)
    cw, ch = layer.size
    sx, sy = cw / 1920, ch / 1080
    x0, y0, x1, y1 = K2_LOGO_BOX
    bw = round(x1 * sx) - round(x0 * sx)
    bh = round(y1 * sy) - round(y0 * sy)
    logo = ImageOps.contain(logo, (bw, bh), method=Image.Resampling.LANCZOS)
    pos = (round(x0 * sx) + (bw - logo.width) // 2, round(y0 * sy) + (bh - logo.height) // 2)
    layer.alpha_composite(logo, pos)
    return layer


def frame_mask(png_path: Path):
    """Trả về (ảnh RGBA, mảng bool pixel VIỀN = pixel không trong suốt) của khung1 cũ."""
    im = Image.open(png_path).convert("RGBA")
    a  = np.array(im)
    return im, a[:, :, 3] > 50


def ly_do_ffmpeg(err_tail: str) -> str:
    """Một dòng lý do từ đuôi stderr ffmpeg: dòng phình bộ nhớ nếu có, không thì dòng lỗi
    cuối cùng (bỏ các dòng thống kê x264/nvenc vô nghĩa)."""
    dong = [d.strip() for d in (err_tail or "").splitlines() if d.strip()]
    for d in dong:
        if d.startswith(PHINH_BO_NHO):
            return d
    rac = ("frame=", "[libx264", "bx264", "x264 @", "mb ", "kb/s", "video:", "[aac", "[out#")
    co_ly = [d for d in dong if not any(r in d for r in rac)]
    if not co_ly:
        return "ffmpeg dừng giữa chừng không ghi lý do (thường do hết bộ nhớ hoặc bị tắt)"
    return co_ly[-1][:200]


def clip_kich_thuoc(videos) -> dict:
    """{clip: (rộng, cao)} cho kho clip — cache theo (kích thước file, mtime) như
    probe_durations. Clip không đọc được thì vắng mặt trong kết quả."""
    global _wh_cache
    if _wh_cache is None:
        try:
            _wh_cache = json.loads(WH_CACHE_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError):
            _wh_cache = {}
    ket, them = {}, 0
    for v in videos:
        try:
            st = Path(v).stat()
            key = str(Path(v).resolve())
            sig = [st.st_size, st.st_mtime_ns]
            hit = _wh_cache.get(key)
            if isinstance(hit, list) and len(hit) == 4 and hit[:2] == sig:
                ket[v] = (int(hit[2]), int(hit[3]))
                continue
            w, h = get_resolution(v)
            _wh_cache[key] = [*sig, w, h]
            ket[v] = (w, h)
            them += 1
        except (OSError, RuntimeError):
            pass
    if them:
        try:
            WH_CACHE_FILE.write_text(json.dumps(_wh_cache, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return ket


def bo_clip_doc(videos, log=print) -> list:
    """Kho video NGANG chỉ lấy clip ngang (13/12/2026): clip dọc (cao > rộng, vd nauan24–35
    1080×1920) lẫn vào danh sách ghép làm ffmpeg đổi cỡ khung giữa chừng, kèm outro thì
    phình bộ nhớ tới ~70 GB rồi chết → bỏ ra và ghi tên vào nhật ký. Không đo được cỡ thì
    giữ nguyên (đã qua probe thời lượng). Bỏ hết sạch (kho toàn clip dọc) → giữ nguyên để
    không chặn lượt dựng, kèm cảnh báo."""
    videos = list(videos)
    wh = clip_kich_thuoc(videos)
    doc = [v for v in videos if v in wh and wh[v][1] > wh[v][0]]
    if not doc:
        return videos
    con = [v for v in videos if v not in doc]
    ten = ", ".join(Path(v).name for v in doc[:8]) + (" ..." if len(doc) > 8 else "")
    if not con:
        log(f"⚠️ Kho video ngang toàn clip DỌC ({len(doc)} clip) — vẫn dùng, nhưng nên chuyển "
            f"chúng sang kho videodoc/: {ten}")
        return videos
    log(f"↕ Bỏ {len(doc)} clip DỌC khỏi kho video ngang (chỉ ghép clip ngang): {ten}")
    return con


def gom_clip_kho(source_dir, log=print) -> tuple[list[Path], str]:
    """Gom clip .mp4 để ghép random → (danh sách clip, tên kho để ghi log/lỗi).

    source_dir: None/rỗng → cả videongang/ (kho gốc rỗng vì đã dồn clip vào thư mục
    con thì gom MỌI thư mục con); 1 đường dẫn → thư mục đó; list/tuple đường dẫn
    (01/11/2026, ô "Nguồn ngang" tick nhiều) → gộp clip của tất cả rồi build_playlist
    xáo chung. Không có clip → RuntimeError.
    """
    if not source_dir:
        dirs = []
    elif isinstance(source_dir, (str, Path)):
        dirs = [Path(source_dir)]
    else:
        dirs = [Path(d) for d in source_dir if d]
    if not dirs:
        ten = str(VIDEO_DIR)
        videos = sorted(VIDEO_DIR.glob("*.mp4"))
        if not videos:
            videos = sorted(VIDEO_DIR.rglob("*.mp4"))
            if videos:
                log(f"📁 Nguồn video ngang: tất cả thư mục con ({len(videos)} clip)")
    else:
        ten = " + ".join(f"{d.name}/" for d in dirs)
        videos = sorted({v for d in dirs for v in d.glob("*.mp4")})
        if videos:
            log(f"📁 Nguồn video ngang: {ten} ({len(videos)} clip)")
    if not videos:
        raise RuntimeError(f"Không có file .mp4 nào trong: {ten}")
    return videos, ten


def build_video(audio_file: Path, *, mode: str = MODE, log=print, effect=None,
                progress=None, skip_existing=False, output: Path | None = None,
                source_dir=None, logo: Path | None = None, goc_out: Path | None = None,
                source_video: Path | None = None, source_zoom: float = 1.0,
                source_flip: bool = False, che_chu: bool = False,
                source_sticker=None, intro: Path | None = None,
                source_cat_dau: float = 0.0, outro: Path | None = None) -> Path:
    """
    Dựng video ngang không khung + logo nhỏ từ một file audio cụ thể.

    che_chu: (08/11/2026, ô ✂ "Che chữ Trung cháy sẵn", mặc định TẮT) True → cắt bỏ mép trên
             CAT_TREN_MIN / dưới CAT_DUOI_MIN của clip rồi lót dải đen mỏng (logo nằm trong
             dải dưới); False → giữ NGUYÊN khung hình gốc 1:1, không cắt, logo góc trên phải.

    goc_out: (08/09/2026) đường dẫn để xuất THÊM "video gốc" — đoạn video đã ghép +
             hiệu ứng, đã phóng/cắt đúng 1920×1080 nhưng CHƯA dán logo — ngay trong
             cùng lượt ffmpeg (đầu ra thứ hai, không tiếng, nén nhẹ hơn 4 bậc). Bản dọc
             (video_doc_khung) dùng lại file này thay vì ghép clip dọc. Kèm file .json
             cùng tên ghi logo đã chọn + bố cục. None = không xuất.

    Trả về đường dẫn video kết quả. Ném RuntimeError nếu thiếu tài nguyên hoặc
    ffmpeg lỗi (để bên gọi — ví dụ GUI — bắt và hiển thị). `log` là hàm nhận
    chuỗi để ghi tiến trình (mặc định print; GUI truyền logging.info).

    progress: hàm tùy chọn (pct, cur, total, speed) để cập nhật thanh tiến trình
              GUI thay cho việc spam % ra log (xem run_ffmpeg_progress).
    skip_existing: nếu True và video kết quả đã tồn tại thì trả về luôn, KHÔNG
                   dựng lại (chế độ ♻ "chỉ dựng phần còn thiếu").

    output: đường dẫn video kết quả tùy chọn. None (mặc định) → đặt cạnh audio với
            tên <tên_audio>_videodone.mp4. Truyền vào để đặt tên riêng (vd YOUTUBE.mp4);
            skip_existing khi đó kiểm tra ĐÚNG file này nên vẫn "chỉ dựng phần còn thiếu".

    effect: đường dẫn file hiệu ứng (vd .mov có alpha trong scripts/hieuung/).
            Nếu có, hiệu ứng được phủ THẲNG vào video ghép TRƯỚC khi phóng/cắt (lặp
            lại nếu ngắn hơn audio). None = không thêm.

    source_dir: thư mục kho clip ngang để ghép random. None (mặc định) → dùng cả
                videongang/. Truyền 1 thư mục con (vd videongang/thiennhien) để chỉ
                ghép clip theo chủ đề đó, hoặc LIST thư mục con (01/11/2026) → gộp
                clip của tất cả rồi xáo chung (xem gom_clip_kho).

    logo: file logo dán góc trên phải. None (mặc định) → chọn NGẪU NHIÊN một màu trong
          kho logo thumbnail (xem random_logo). Không có file → dựng không logo.
          CHỈ có tác dụng khi DAN_LOGO = True; mặc định (09/12/2026) tắt → không dán gì.

    source_video: (24/10/2026) MỘT video làm nguồn hình thay cho kho clip (video tải
        xuống của tập): tiếng gốc KHÔNG map vào đầu ra (= tắt tiếng), thời lượng kéo/
        nén khớp audio (ti_le_keo), phần thiếu/thừa lặp hoặc cắt. Không đọc được file
        → ghép clip kho như cũ. source_zoom: phóng to nội dung bấy nhiêu lần rồi cắt
        (1.2 = 120%) — thay cho ZOOM mặc định của kho clip.
    source_flip: (07/12/2026, ô ↔ "Lật ngang") True → hflip video nguồn (soi gương trái↔
        phải, như --lat bước ④ myvideo) ngay đầu chuỗi lọc: hiệu ứng, phóng/cắt, logo làm
        sau nên không bị lật; video gốc cho bản dọc (goc_out) tách sau hflip nên cũng lật.
        Chỉ áp khi dùng source_video; kho clip bỏ qua.
    source_sticker: (08/12/2026, khung 🎛 Chỉnh trước ở bảng tập web — scripts/video_chinhtruoc.py)
        (png, x, y, w) → dán PNG nền trong suốt (mẫu LIVE / ĐĂNG KÝ KÊNH như myvideo) lên video
        nguồn SUỐT CẢ BÀI tại (x, y) rộng w — toạ độ PIXEL VIDEO GỐC sau lật, TRƯỚC khi phóng/
        cắt nên phóng theo hình và che được logo/chữ của video gốc; video gốc cho bản dọc
        (goc_out) tách sau đó nên cũng có. Chỉ áp khi dùng source_video; None = không dán.
    intro: (09/12/2026, scripts/video_intro.py — kho myvoice/intro/) file video intro kênh ghép vào
        ĐẦU video ngang NGAY TRONG lượt ffmpeg này (bộ lọc concat): scale/pad về cw×ch, tiếng đổi
        mẫu về cùng sample rate / số kênh với giọng đọc (lấy mức cao hơn). Video gốc cho bản dọc
        (goc_out) tách TRƯỚC chỗ ghép nên không có intro. Thời lượng ra = intro + audio. None = không.
    outro: (12/12/2026, scripts/video_outro.py — kho myvoice/outro/) file video outro kênh ghép vào
        CUỐI video ngang, cùng bộ lọc concat với intro (video_intro.loc_ghep_dau_cuoi) — bật một hay
        cả hai vẫn chỉ MỘT lượt ffmpeg. Chuẩn hoá hình/tiếng như intro; video gốc (goc_out) không có.
        Thời lượng ra = intro + audio + outro. None = không.
    source_cat_dau: (11/12/2026, khung 🎛 Chỉnh trước tập — scripts/video_chinhtruoc.py, mặc định 5 s)
        ✂ BỎ N giây ĐẦU video nguồn trước khi làm video nền (nhạc hiệu / lời mở đầu): ffmpeg -ss
        đặt TRƯỚC -i nên cắt chính xác (có encode lại) và -stream_loop lặp lại cũng từ mốc đó;
        thời lượng còn lại mới đem kéo khớp audio. Cùng cấp với tắt tiếng gốc — nhận diện/dịch
        đã nghe trọn video trước đó. Chỉ áp khi dùng source_video; còn lại < 0,5 s → không bỏ.
    """
    # Trả về sớm nếu đã có sẵn (chế độ dùng lại) — tránh dựng lại tốn thời gian.
    audio_file = Path(audio_file)
    output = Path(output) if output else audio_file.parent / (audio_file.stem + "_videodone.mp4")
    if skip_existing and video_hop_le(output):
        log(f"♻ Video ngang đã có → bỏ qua dựng lại: {output.name}")
        return output
    if skip_existing and output.exists():
        log(f"⚠️ {output.name} có sẵn nhưng CỤT/không đọc được (ffmpeg lần trước bị ngắt) → dựng lại.")

    # DAN_LOGO = False (mặc định từ 09/12/2026) → không dán logo, kể cả khi bên gọi truyền file.
    logo = (Path(logo) if logo else random_logo()) if DAN_LOGO else None

    # Chuẩn hóa hiệu ứng: bỏ qua nếu rỗng hoặc file không tồn tại.
    effect = Path(effect) if effect else None
    if effect and not effect.exists():
        log(f"[Cảnh báo] Không tìm thấy file hiệu ứng, bỏ qua: {effect}")
        effect = None

    # 🎞 Video nguồn: một file thay cho kho clip; không đọc được thì lùi về kho.
    nguon = Path(source_video) if source_video else None
    nguon_dur = 0.0
    if nguon:
        if not nguon.is_file():
            log(f"[Cảnh báo] Không thấy video nguồn {nguon} → ghép clip kho như cũ.")
            nguon = None
        else:
            try:
                nguon_dur = get_duration(nguon)
            except Exception as e:
                log(f"[Cảnh báo] Không đọc được video nguồn {nguon.name} ({e}) → ghép clip kho như cũ.")
                nguon = None
            if nguon and nguon_dur <= 0.5:
                log(f"[Cảnh báo] Video nguồn {nguon.name} quá ngắn ({nguon_dur:.2f}s) → ghép clip kho như cũ.")
                nguon = None
    # ✂ Bỏ N giây đầu video nguồn (khung 🎛 Chỉnh trước tập): trừ vào thời lượng trước khi tính kéo.
    cat_dau = 0.0
    if nguon:
        try:
            cat_dau = max(0.0, float(source_cat_dau or 0.0))
        except (TypeError, ValueError):
            cat_dau = 0.0
        if cat_dau > 0 and nguon_dur - cat_dau < 0.5:
            log(f"[Cảnh báo] Video nguồn {nguon.name} chỉ dài {nguon_dur:.2f}s, không bỏ được {cat_dau:g}s đầu → giữ nguyên.")
            cat_dau = 0.0
        elif cat_dau > 0:
            nguon_dur -= cat_dau
    # 🏷 Hình dán chỉ đi cùng video nguồn; mẫu mất file / cỡ vô lý → bỏ, không hỏng lượt dựng.
    hd = chuan_sticker(source_sticker) if nguon else None
    if source_sticker and nguon and not hd:
        log(f"[Cảnh báo] Hình dán không hợp lệ hoặc không thấy file ({source_sticker}) → không dán.")
    ten_kho = ""
    if nguon:
        videos = [nguon]
    else:
        # Kho clip: cả videongang/, 1 thư mục con, hay nhiều thư mục con gộp lại.
        videos, ten_kho = gom_clip_kho(source_dir, log)

    if not audio_file.exists():
        raise RuntimeError(f"Không tìm thấy audio: {audio_file}")
    audio_dur  = get_duration(audio_file)

    cw, ch = CANVAS_W, CANVAS_H
    tmp = Path(tempfile.gettempdir())
    # Phóng: video nguồn theo source_zoom (ô 🎞 bên GUI/web), kho clip theo ZOOM (1:1).
    try:
        zoom = max(1.0, min(float(source_zoom or 1.0), 3.0)) if nguon else ZOOM
    except (TypeError, ValueError):
        zoom = ZOOM
    # 🎞 Video nguồn hẹp hơn 16:9 → giữ trọn ở giữa, hai bên là bìa (khớp khung 🎛 xem trước).
    nguon_wh = (0, 0)
    if nguon:
        try:
            nguon_wh = get_resolution(nguon)
        except Exception:                           # noqa: BLE001 — không đo được thì như fill
            nguon_wh = (0, 0)
    nen_mo = nguon is not None and nguon_hep(nguon_wh[0], nguon_wh[1], cw, ch)
    # Kiểu bìa của tập: theo số tập ở tên thư mục, ghi vào YOUTUBE_goc.json để bản dọc dùng cùng kiểu.
    kieu_bia = video_bia.kieu_cua_tap(output.parent.name)
    bia = None
    if nen_mo:
        o_video = o_bia_doc(*nguon_wh, zoom, ch, bool(che_chu), cw)
        bia = video_bia.ve_ngang(kieu_bia, o_video)
    if bia is not None:
        nen_mo = False
        loc_dat, zoom, thanh = loc_bia_doc(cw, ch, *nguon_wh, zoom, o_video, bool(che_chu),
                                           video_bia.lot_video_mo(kieu_bia))
    elif nen_mo:
        loc_dat, zoom, thanh = loc_nen_mo(cw, ch, zoom, bool(che_chu))
    elif mode == "fill":
        loc_dat, zoom, thanh = loc_phu_kin(cw, ch, zoom, bool(che_chu))
    else:  # fit: thu vừa khít (giữ trọn hình), căn giữa, dải đen phần còn lại
        loc_dat = (f"scale={cw}:{ch}:force_original_aspect_ratio=decrease,"
                   f"pad={cw}:{ch}:(ow-iw)/2:(oh-ih)/2:black")
        thanh = 0
    logo_path, co_logo, logo_vi_tri = lop_logo((cw, ch), logo, tmp / "khung_logo.png", thanh)
    if bia is not None:
        # Bìa đi chung lớp phủ PNG với logo (logo, nếu có, nằm trên bìa) — không thêm input ffmpeg.
        bia.alpha_composite(Image.open(logo_path).convert("RGBA"))
        bia.save(logo_path)

    concat_list = None
    keo = 1.0
    ghi_da_lay, da_lay_mo_ta = None, ""
    if nguon:
        # Một video: kéo/nén thời lượng cho khớp audio (lời đọc là bản dịch của chính
        # video này nên hình đi cùng lời); lệch quá mức kẹp thì lặp/cắt phần còn lại.
        keo = ti_le_keo(nguon_dur, audio_dur)
        seq, total = [nguon], nguon_dur * keo
    else:
        # Ghép random tới khi đủ thời lượng audio (clip lỗi đã bị loại khỏi durations).
        # 18/11/2026: chỉ bốc clip CHƯA lấy ở các lần dựng trước; hết thì reset nguồn đang
        # chọn rồi lấy lại từ đầu. Dấu "đã lấy" chỉ ghi khi dựng XONG (ghi_da_lay ở cuối).
        durations = probe_durations(videos, log)
        videos = [v for v in videos if v in durations]
        videos = bo_clip_doc(videos, log)
        if not videos:
            raise RuntimeError(f"Không đọc được clip nào trong: {ten_kho}")
        seq, total, ghi_da_lay, da_lay_mo_ta = clip_da_lay.chon_co_nho(
            videos, durations, audio_dur)

        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt",
                                         delete=False, encoding="utf-8") as f:
            concat_list = Path(f.name)
            for v in seq:
                f.write(f"file '{v.as_posix()}'\n")

    log(f"Bố cục     : {cw}x{ch} không khung, "
        + (f"video nguồn {nguon_wh[0]}×{nguon_wh[1]} phóng gần kín 16:9 nên không còn chỗ cho bìa, "
           if nen_mo else "")
        + (f"video nguồn {nguon_wh[0]}×{nguon_wh[1]} ở giữa, hai bên bìa kiểu {kieu_bia} "
           f"“{video_bia.KIEU[kieu_bia]['ten']}”, " if bia is not None else "")
        + (f"✂ che chữ Trung: bỏ mép trên {CAT_TREN_MIN:.0%} / dưới {CAT_DUOI_MIN:.0%} của clip"
           if che_chu else "giữ nguyên khung hình gốc (không cắt mép)")
        + (f", dải đen trên/dưới ≈ {thanh} px" if thanh else ""))
    if logo is None:
        log("Logo       : KHÔNG dán (DAN_LOGO = False, bỏ logo cũ từ 09/12/2026)")
    else:
        log(f"Logo       : {logo.name if co_logo else '(không thấy) ' + str(logo)} — {logo_vi_tri}")
    log(f"Chế độ     : {mode}  (" + ("giữ 1:1, không phóng" if zoom <= 1.0 + 1e-6 else
        f"phóng {zoom:.3g}x lanczos + làm nét nhẹ") + ")")
    log(f"Audio      : {audio_file.name}  ({audio_dur:.2f}s)")
    lat = bool(source_flip) and nguon is not None
    if nguon:
        log(f"Video nguồn: {nguon.name} ({nguon_dur:.2f}s"
            + (f" sau khi ✂ bỏ {cat_dau:g}s đầu" if cat_dau else "") + f") → kéo x{keo:.3f} = {total:.2f}s, "
            f"tắt tiếng gốc, phóng to {zoom * 100:.0f}%" + (", ↔ lật ngang" if lat else "")
            + ("" if total >= audio_dur - 0.05 else " (ngắn hơn audio → lặp lại từ đầu)"))
        if hd:
            log(f"Hình dán   : {hd[0].name} tại ({hd[1]}, {hd[2]}) rộng {hd[3]}px (px video gốc) — suốt cả bài")
    else:
        log(f"Kho video  : {len(videos)} clip -> ghép {len(seq)} đoạn ({total:.2f}s)")
        log(f"Clip đã lấy: {da_lay_mo_ta}")
    log(f"Hiệu ứng   : {effect.name if effect else '(không)'}")
    # 🎬 Intro ghép đầu (09/12/2026) / outro ghép cuối (12/12/2026): đo trước để biết tổng
    # thời lượng + mẫu tiếng chung (mức cao nhất của giọng + intro + outro).
    intro = Path(intro) if intro else None
    outro = Path(outro) if outro else None
    intro_dur, outro_dur, ghep_sr, ghep_layout = 0.0, 0.0, 0, "stereo"
    if intro or outro:
        import video_intro
        ts_giong = video_intro.thong_so(audio_file)
        ghep_sr, ghep_layout = video_intro.chon_am_thanh(ts_giong, {})
        if intro and not intro.is_file():
            log(f"⚠️ Intro không thấy file → dựng KHÔNG intro: {intro}")
            intro = None
        if outro and not outro.is_file():
            log(f"⚠️ Outro không thấy file → dựng KHÔNG outro: {outro}")
            outro = None
        if intro:
            ts_intro = video_intro.thong_so(intro)
            intro_dur = ts_intro["dur"]
            ghep_sr, ghep_layout = video_intro.chon_am_thanh({"sr": ghep_sr, "ch": 2 if ghep_layout == "stereo" else 1}, ts_intro)
            log(f"Intro      : {intro.name} ({intro_dur:.2f}s, {ts_intro['w']}×{ts_intro['h']}) ghép đầu; "
                f"video gốc cho bản dọc không có intro")
        if outro:
            ts_outro = video_intro.thong_so(outro)
            outro_dur = ts_outro["dur"]
            ghep_sr, ghep_layout = video_intro.chon_am_thanh({"sr": ghep_sr, "ch": 2 if ghep_layout == "stereo" else 1}, ts_outro)
            log(f"Outro      : {outro.name} ({outro_dur:.2f}s, {ts_outro['w']}×{ts_outro['h']}) ghép cuối; "
                f"video gốc cho bản dọc không có outro")
        if intro or outro:
            log(f"Tiếng ghép : {ghep_sr} Hz {ghep_layout}")
    tong_dur = audio_dur + intro_dur + outro_dur
    log(f"Đầu ra     : {output}")

    # ── Bước 1: phủ hiệu ứng THẲNG vào video thô (trước khi phóng/cắt) ──────────
    # Hiệu ứng được scale đúng kích thước video ghép rồi overlay lên video, nên
    # bong bóng "dính" vào nội dung video và bị phóng/cắt cùng video.
    src_label = "[0:v]"
    pre = ""
    # Inputs: 0=video 1=lớp logo 2=audio [3=hiệu ứng] [kế=hình dán] — chỉ số hình dán tính ở đây
    # để chuỗi lọc và build_cmd cùng một số.
    vi_hd = (4 if effect else 3) if hd else None
    if nguon:
        # Kéo/nén thời lượng (setpts) rồi ép fps cho đều khung hình; tiếng gốc không
        # map ra đầu ra nên tự TẮT (file tải về giữ nguyên tiếng).
        # ↔ hflip đứng ĐẦU chuỗi (trước hiệu ứng / phóng / logo) → chỉ hình gốc bị lật;
        # 🏷 hình dán đè ngay sau đó (toạ độ px video gốc), trước hiệu ứng / phóng.
        pre = loc_nguon(lat, keo, hd, vi_hd)
        src_label = "[nguon]"
    if effect:
        vw, vh = get_resolution(seq[0])   # các clip đã chuẩn hoá cùng độ phân giải
        pre += (
            f"[3:v]scale={vw}:{vh}:force_original_aspect_ratio=increase,"
            f"crop={vw}:{vh},format=rgba[fx];"
            f"{src_label}[fx]overlay=0:0:shortest=0[srcfx];"
        )
        src_label = "[srcfx]"

    # ── Bước 2: đặt video vào khung cw×ch (loc_dat đã dựng ở trên: cắt mép + dải đen) ──
    noi_dung = loc_dat + ",setsar=1"
    goc_out = Path(goc_out) if goc_out else None
    if goc_out:
        # Video gốc cho bản dọc tách ra TRƯỚC khi cắt/đặt: giữ NGUYÊN cỡ clip (chỉ ép chẵn
        # cho yuv420p) để bản dọc tự cắt đúng vùng cần (1:1, không phóng).
        place = (f"{src_label}split[c1][c2];[c1]{noi_dung}[vid];"
                 f"[c2]scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1[goc];")
    else:
        place = f"{src_label}{noi_dung}[vid];"

    # ── Bước 3: dán lớp logo (PNG trong suốt đã vẽ đúng cw×ch, không scale mỗi frame)
    # Inputs: 0=video(ghép) 1=lớp logo 2=audio [3=hiệu ứng] [kế=hình dán] [kế=intro] [cuối=outro]
    # ── Bước 4 (🎬 intro / outro): nối intro vào TRƯỚC và/hoặc outro vào SAU [main] bằng MỘT
    #    concat; video chính (lặp vô hạn) cắt đúng audio_dur trước khi nối. Không có gì → [out]
    #    như cũ, tiếng map thẳng 2:a.
    vi_ke = 3 + (1 if effect else 0) + (1 if hd else 0)
    vi_intro = vi_ke if intro else None
    vi_outro = (vi_ke + (1 if intro else 0)) if outro else None
    if intro or outro:
        filt = (pre + place + "[vid][1:v]overlay=0:0[main];"
                + video_intro.loc_ghep_dau_cuoi(vi_intro, vi_outro, "[main]", "[2:a]", cw, ch,
                                                audio_dur, ghep_sr, ghep_layout,
                                                fps=NGUON_FPS if nguon else 0.0))
    else:
        filt = pre + place + "[vid][1:v]overlay=0:0[out]"

    def _codec(gpu, them=0):
        """Tham số mã hoá; `them` = nới chất lượng (CQ/CRF + them) cho đầu ra phụ."""
        if gpu:
            return [
                "-c:v", "h264_nvenc",
                "-preset", "p5",        # cân bằng tốc độ/chất lượng (p7 chậm nhất; p5 nhanh hơn nhiều, mắt thường gần như không phân biệt)
                "-tune", "hq",
                "-rc", "vbr",
                "-cq", str(NVENC_CQ + them),
                "-b:v", "0",            # để CQ tự cấp bitrate theo cảnh
                "-profile:v", "high",
            ]
        return [
            "-c:v", "libx264", "-preset", "slow",
            "-crf", str(X264_CRF + them), "-profile:v", "high",
        ]

    def build_cmd(gpu):
        codec = _codec(gpu)
        cmd = [
            "ffmpeg", "-y",
            "-stream_loop", "-1",                       # lặp video nền: không hết frame trước audio
            # 0: video nguồn (một file, 🎞; ✂ -ss TRƯỚC -i bỏ quãng đầu, lặp lại cũng từ mốc đó)
            # hoặc danh sách clip ghép
            *((["-ss", f"{cat_dau:.3f}"] if cat_dau > 0 else []) + ["-i", str(nguon)] if nguon
              else ["-f", "concat", "-safe", "0", "-i", str(concat_list)]),
            "-loop", "1", "-i", str(logo_path),  # 1: lớp logo (PNG trong suốt cw×ch)
            "-i", str(audio_file),               # 2: audio
        ]
        if effect:
            # -stream_loop -1: lặp vô hạn input hiệu ứng (sẽ bị -t cắt đúng độ dài).
            cmd += ["-stream_loop", "-1", "-i", str(effect)]   # input 3
        if vi_hd is not None:
            # 🏷 PNG hình dán: ảnh tĩnh 1 khung — overlay (eof_action=repeat mặc định) giữ
            # khung đó suốt video nên không cần -loop.
            cmd += ["-i", str(hd[0])]                           # input vi_hd (3 hoặc 4)
        if vi_intro is not None:
            cmd += ["-i", str(intro)]                           # input vi_intro: 🎬 intro kênh
        if vi_outro is not None:
            cmd += ["-i", str(outro)]                           # input vi_outro: 🎬 outro kênh
        cmd += [
            "-filter_complex", filt,
            "-map", "[out]",
            *(["-map", "[outa]"] if (vi_intro is not None or vi_outro is not None) else ["-map", "2:a"]),
            "-t", f"{tong_dur:.6f}",            # cắt đúng bằng intro + độ dài audio + outro
            *codec,
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            str(output),
        ]
        if goc_out:
            # Đầu ra thứ hai: video gốc (không tiếng, chưa phóng/cắt, chưa logo) cho bản dọc —
            # cùng lượt giải mã; nén nhẹ hơn main 2 bậc (là nguồn phóng của bản dọc nên không hạ sâu).
            cmd += ["-map", "[goc]", "-an", "-t", f"{audio_dur:.6f}",
                    *_codec(gpu, 2), "-pix_fmt", "yuv420p", str(goc_out)]
        return cmd

    if goc_out:
        log(f"Video gốc  : {goc_out.name} (video đã ghép nguyên cỡ clip, chưa cắt, chưa logo) "
            f"→ bản dọc tự cắt vùng giữa 1:1")
    use_gpu = USE_GPU and has_nvenc()
    log("Đang dựng video... (GPU - h264_nvenc)" if use_gpu else "Đang dựng video... (CPU - libx264)")
    rc, err_tail = run_ffmpeg_progress(build_cmd(use_gpu), tong_dur, log, progress=progress)
    # GPU lỗi (driver/độ phân giải/encoder) → thử lại bằng CPU để không hỏng cả lượt dựng.
    # 13/12/2026: ghi LÝ DO thật (dòng cuối stderr) thay vì chỉ "GPU lỗi"; phình bộ nhớ là do
    # chuỗi lọc/clip chứ không phải card → CPU cũng hỏng y vậy, khỏi mất thêm nửa tiếng.
    if rc != 0 and use_gpu:
        ly_do = ly_do_ffmpeg(err_tail)
        if PHINH_BO_NHO in err_tail:
            log(f"⛔ Dựng video hỏng: {ly_do} — không thử lại bằng CPU (lỗi không do card).")
        else:
            log(f"GPU lỗi (mã {rc}): {ly_do}")
            log("→ thử lại bằng CPU (libx264)...")
            rc, err_tail = run_ffmpeg_progress(build_cmd(False), tong_dur, log, progress=progress)
    # Dọn file tạm — bỏ qua nếu Windows còn khóa (không để rớt cả lượt dựng đã xong).
    for tmp_path in (concat_list, logo_path):
        if tmp_path is None:          # video nguồn: không có danh sách ghép
            continue
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
    if rc != 0:
        # không để file cụt lại thành "đã có" — kể cả file đọc được mà thiếu đoạn cuối
        xoa_video_cut(output, goc_out, log=log,
                      can_dai={output: tong_dur, **({goc_out: audio_dur} if goc_out else {})})
        raise RuntimeError(f"ffmpeg lỗi ({ly_do_ffmpeg(err_tail)}):\n{err_tail}")

    if ghi_da_lay:
        ghi_da_lay(log)       # dựng xong mới đánh dấu clip "đã lấy" cho lần sau khỏi trùng

    if goc_out and goc_out.exists():
        # Ghi kèm bố cục + logo đã chọn: bản dọc dán logo cùng màu, và tập nào mất file gốc
        # thì biết lấy cả khung hình YOUTUBE.mp4 (layout "toanman" = không có viền khung).
        # "goc": "raw" = file gốc chưa cắt mép → bản dọc phải tự bỏ CAT_TREN_MIN/CAT_DUOI_MIN.
        try:
            goc_out.with_suffix(".json").write_text(json.dumps({
                "layout": "toanman", "goc": "raw", "che": bool(che_chu),
                "cat": [CAT_TREN_MIN, CAT_DUOI_MIN], "logo": logo.name if co_logo else "",
                "frame": "", "bg": "", "canvas": [cw, ch],
                "inner": [0, 0, cw, ch], "box": [0, 0, cw, ch], "audio": audio_file.name,
                "source_video": nguon.name if nguon else "",
                "lat": lat,                      # ↔ đã lật ngang hình gốc
                "cat_dau": round(cat_dau, 3),    # ✂ giây đầu video nguồn đã bỏ
                "bia": kieu_bia,                 # kiểu bìa của tập (video_bia) — bản dọc theo kiểu này
                "hinhdan": hd[0].name if hd else "",   # 🏷 hình dán đã dán vào hình gốc
                # 🎬 intro chỉ có ở YOUTUBE.mp4 (ghép đầu, dài intro_dur) — video gốc KHÔNG có,
                # nên mốc giờ YOUTUBE.mp4 = mốc video gốc + intro_dur.
                "intro": intro.name if intro else "", "intro_dur": round(intro_dur, 3),
                # 🎬 outro ghép cuối YOUTUBE.mp4 (12/12/2026) — video gốc cũng KHÔNG có.
                "outro": outro.name if outro else "", "outro_dur": round(outro_dur, 3),
            }, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception as e:
            log(f"[Cảnh báo] Không ghi được {goc_out.with_suffix('.json').name}: {e}")

    final_dur = get_duration(output)
    size_mb   = output.stat().st_size / 1024 / 1024
    log(f"Hoàn tất! Thời lượng {final_dur:.2f}s — {size_mb:.1f} MB — {output}")
    return output


def main():
    audio_file = find_audio()
    try:
        build_video(audio_file)
    except Exception as e:
        print(f"[LỖI] {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
