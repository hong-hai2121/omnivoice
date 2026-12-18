# -*- coding: utf-8 -*-
"""doan.py — Video DÀI chia thành các ĐOẠN ~30 phút, chạy quy trình từng đoạn rồi GHÉP.

Vì sao (22/10/2026, theo yêu cầu người dùng): bài 2 giờ chạy nguyên khối thì mỗi
bước là một lượt dài không có điểm dừng (Gemini vài chục lô liền, hàng nghìn câu
TTS, một lệnh ffmpeg 2 giờ 30), lỗi giữa chừng là mất cả lượt; và bộ xếp
timeline chống đè chỉ cứu được khi còn khe trống — tiếng Việt dài hơn hình thì
cả bài dồn về cuối. Chia ~30 phút: mỗi đoạn tự cân trong khung của nó, bước
nào hỏng chỉ làm lại đoạn đó, kết quả từng đoạn giữ nguyên trên đĩa.

Cắt Ở ĐÂU: bước ① đã nhận diện giọng nói cả bài (mốc giờ từng chữ) nên biết
câu nào kết thúc lúc nào — tới mốc 30 phút thì ĐỢI HẾT CÂU đang nói mới cắt
(ưu tiên câu có dấu kết 。！？; không có thì khe lặng dài nhất), muộn nhất 35
phút; đoạn dài 30–35 phút là bình thường. Mốc cắt nằm GIỮA khe lặng hai câu
nên không câu nào bị bổ đôi; đoạn cuối ngắn dưới 5 phút thì gộp vào đoạn trước.

Tên file (cùng thư mục với gốc, bước ①–④ dùng y hệt một video thường):
    <tên>_x0.7_doan.json          sổ đoạn (speed, mốc giây THEO VIDEO ĐÃ CHẬM)
    <tên>_d01_x0.7.mp4 / .srt     đoạn 1: video chậm + SRT gốc (mốc giờ tính từ 0)
    <tên>_d01_x0.7_vi.srt, _vi_audio.wav, _vi_sapxep.srt, _sub.mp4 …  kết quả từng bước
    <tên>_x0.7.mp4, _vi.srt, _vi_audio.wav, _vi_sapxep.srt, _sub.mp4
                                  bản GHÉP của cả bài — đúng tên bước sau / SEO /
                                  thumbnail / đăng bài vẫn tìm, nên phần còn lại
                                  của web không phải biết gì về đoạn.

Ghép thế nào: video nối bằng concat demuxer -c copy (các đoạn cùng một script
dựng nên cùng codec/cỡ khung — không encode lại, không mất chất); SRT/timeline
cộng mốc giờ theo THỜI LƯỢNG THẬT của từng đoạn video (ffprobe) nên khớp với
video đã nối tới từng mili giây; audio wav cắt/đệm mỗi đoạn đúng bằng thời
lượng đoạn video rồi nối tiếp.

Ai dùng: video_chamlai_srt.py (--chia-doan: ghi sổ + SRT từng đoạn + render từng
đoạn + nối video chậm), chay_doan.py (chạy ②③④ từng đoạn rồi ghép), web/steps.py
(ẩn các hàng đoạn khỏi bảng, đếm số đoạn).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# ── TÊN FILE KIỂU MỚI (06/12/2026) ───────────────────────────────────────────
# User: "không đặt tên file tạo ra bằng tiếng Trung nữa" — thư mục của video vẫn mang
# tên gốc (tiếng Trung), còn MỌI file bên trong đặt tên ngắn dễ hiểu:
#     <tên>/video_x0.8.mp4, .srt, _vi.srt, _words.json, _doan.json, _seo.json…   cả bài
#     <tên>/doan01_x0.8.mp4, .srt, _vi.srt, _sub.mp4…                            đoạn 1
#     <tên>/thu3p/video_thu3p_x0.8.*                                               bản thử
#     <tên>/DONE/youtube.mp4 · tiktok.mp4 · short.mp4                   thành phẩm ④ / <1h / Short
# Tên video thật lấy từ TÊN THƯ MỤC (web/steps.ten_goc, doan.ten_hienthi). Bố cục cũ
# (<tên>/<tên>_x0.8…, DONE/<tên>_x0.8_sub.mp4) vẫn đọc được — kieu_moi() phân biệt hai kiểu
# theo tên gốc; đổi tên kho cũ sang kiểu mới: myvideo/doi_ten_file.py.
TEN_PHIM = "video"                          # gốc cả bài: video_x0.8
TEN_DOAN = "doan"                           # gốc từng đoạn: doan01_x0.8
TEN_DONE = {"_sub.mp4": "youtube.mp4",      # bản ngang YouTube (bước ④)
            "_1h.mp4": "tiktok.mp4",        # bản dọc <1h (TikTok/Facebook)
            "_short.mp4": "short.mp4",      # Short dọc ≤2:50
            "_doc.mp4": "doc.mp4"}          # bản dọc cả bài (--khung doc, cũ)
_KIEU_MOI_RE = re.compile(rf"^(?:{TEN_PHIM}|{TEN_DOAN}\d{{2}})(?:_thu3p|_thu60)?_x\d")
_DOAN_MOI_RE = re.compile(rf"^{TEN_DOAN}(\d{{2}})(?=_x\d)")
_DOAN_CU_RE = re.compile(r"_d(\d{2})(?=_x\d)")
DOAN_RE = re.compile(rf"(?:_d\d{{2}}|^{TEN_DOAN}\d{{2}})_x\d")   # tên đoạn: <tên>_d01_x0.7 | doan01_x0.7
HAU_TO_SO = "_doan.json"
# ── CẮT VIDEO GỐC TRƯỚC (06/12/2026) ─────────────────────────────────────────
# User: "tách trước thành từng video 1h, xấp xỉ, cắt ở khoảng lặng; các video đó để một
# thư mục gọi là video gốc đoạn 1 2 3 4; dựa vào đó nhận diện giọng nói, dịch, làm xong
# các bước từ đầu đến cuối của từng video 1h rồi mới ghép lại". Khác cách cũ (bước ① nhận
# diện CẢ BÀI rồi mới chia 30 phút theo câu): ở đây file nguồn được cắt TRƯỚC bằng
# chia_goc.py (-c copy, không encode, ~N phút, mốc cắt = khoảng lặng gần nhất rồi dính
# vào keyframe) thành <tên>/goc/doan01.mp4…; sau đó MỖI ĐOẠN chạy trọn ①②③④ như một video
# riêng (doan01_x0.8.*), xong hết mới ghép (chay_doan.py --chi-ghep). Bước ① vì thế không
# bao giờ phải nạp 10 tiếng audio vào RAM và hỏng đoạn nào chỉ làm lại đoạn đó.
#   <tên>/goc/doan01.mp4 … doanNN.mp4     video gốc từng đoạn (stream copy)
#   <tên>/video_x0.8_doan.json            sổ đoạn như cũ + "chia_goc": true, mỗi đoạn có
#                                         "goc" (tên file trong goc/), "tu_goc"/"den_goc" (giây gốc)
GOC_TEN = "goc"
_SRT_TIME = re.compile(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2}),(\d{3})")
_XTAG = re.compile(r"_x\d+(?:\.\d+)?")


def kieu_moi(name: str) -> bool:
    """Tên gốc (không đuôi, có tag _x…) theo kiểu mới "video_x0.8" / "doan01_x0.8" /
    "video_thu3p_x0.8"? Kiểu cũ mang tên video tiếng Trung → False."""
    return bool(_KIEU_MOI_RE.match(Path(str(name)).name))


def goc_cua_doan(name: str) -> str:
    """Tên một file ĐOẠN → tên file cả bài tương ứng: "abc_d01_x0.7_vi.srt" → "abc_x0.7_vi.srt",
    "doan01_x0.8.mp4" → "video_x0.8.mp4". Không phải tên đoạn → trả nguyên."""
    if _DOAN_MOI_RE.match(name):
        return _DOAN_MOI_RE.sub(TEN_PHIM, name, count=1)
    return _DOAN_CU_RE.sub("", name, count=1)


def ten_hienthi(base) -> str:
    """Tên video cho NGƯỜI ĐỌC từ một gốc (tương đối trong output hay tuyệt đối): kiểu mới
    → tên THƯ MỤC của video ("<tên>/video_x0.8" → "<tên>", "<tên>/thu3p/video_thu3p_x0.8"
    → "<tên>_thu3p" — giữ đuôi thử như kiểu cũ); kiểu cũ → tên gốc bỏ tag _x… cuối."""
    parts = [p for p in str(base).replace("\\", "/").split("/") if p]
    name = parts[-1] if parts else ""
    tags = list(_XTAG.finditer(name))
    goc = name[:tags[-1].start()] if tags else name
    if kieu_moi(name) and len(parts) > 1:
        thu_muc = parts[-3] if parts[-2] == THU_TEN and len(parts) > 2 else parts[-2]
        duoi = goc[len(TEN_PHIM):] if goc.startswith(TEN_PHIM) else ""
        return f"{thu_muc}{duoi}"
    return goc


# ── Sổ đoạn ──────────────────────────────────────────────────────────────────
def so_path(base) -> Path:
    """<gốc>_doan.json — gốc là đường dẫn KHÔNG đuôi (…/<tên>_x0.7)."""
    return Path(f"{base}{HAU_TO_SO}")


def ten_doan(base_name: str, k: int, tag: str) -> str:
    """Tên gốc của đoạn k: kiểu mới "doan01_x0.7" (base_name là TEN_PHIM); kiểu cũ
    '<tên>' + '_d01' + '_x0.7' — số đoạn chen TRƯỚC tag tốc độ để bảng kết quả nhận ra
    (DOAN_RE) và base_for vẫn cắt đúng tag."""
    if base_name == TEN_PHIM:
        return f"{TEN_DOAN}{k:02d}{tag}"
    return f"{base_name}_d{k:02d}{tag}"


def doc_so(base) -> dict | None:
    try:
        d = json.loads(so_path(base).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("doan") else None
    except (OSError, ValueError):
        return None


def ghi_so(base, speed: float, goc: str, lang: str, doan: list[dict], **extra) -> Path:
    p = so_path(base)
    p.write_text(json.dumps({"speed": speed, "goc": goc, "lang": lang, "doan": doan, **extra},
                            ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def la_chia_goc(base) -> bool:
    """Video này đi theo lối CẮT GỐC TRƯỚC (sổ do chia_goc.py ghi, "chia_goc": true)?"""
    so = doc_so(base)
    return bool(so and so.get("chia_goc"))


def goc_dir(base) -> Path:
    """Thư mục video gốc từng đoạn của gốc `base`: <tên>/goc."""
    return Path(base).parent / GOC_TEN


def goc_cac_doan(base) -> list[Path]:
    """File video GỐC của từng đoạn (<tên>/goc/doan01.mp4…) theo sổ — [] nếu không chia gốc."""
    so = doc_so(base)
    if not so or not so.get("chia_goc"):
        return []
    g = goc_dir(base)
    return [g / d["goc"] for d in so["doan"] if d.get("goc")]


def ke_hoach_goc(tong_s: float, phut: float) -> list[tuple[float, float]]:
    """Kế hoạch cắt video gốc dài `tong_s` giây thành các đoạn ~`phut` phút: chia ĐỀU
    thành N = round(tổng / phút) phần (N ≥ 2 mới chia — bài dưới 1,5 lần cỡ đoạn giữ
    nguyên một khối). Mốc đây chỉ là mốc MỤC TIÊU; chia_goc.py dời từng mốc tới khoảng
    lặng gần nhất rồi dính vào keyframe. Cùng công thức ở web/steps.py (đếm số đoạn lúc
    xếp hàng đợi) và chia_goc.py (lúc cắt) nên hai bên luôn ra cùng N."""
    phut = max(1.0, float(phut))
    tong_s = max(0.0, float(tong_s))
    n = int(round(tong_s / (phut * 60.0)))
    if n < 2:
        return [(0.0, tong_s)]
    buoc = tong_s / n
    return [(i * buoc, tong_s if i == n - 1 else (i + 1) * buoc) for i in range(n)]


def cac_doan(base) -> list[Path]:
    """Gốc (không đuôi) của từng đoạn, theo thứ tự — [] nếu video không chia."""
    so = doc_so(base)
    if not so:
        return []
    return [Path(base).parent / d["ten"] for d in so["doan"]]


# ── ffprobe / ffmpeg ─────────────────────────────────────────────────────────
def thoi_luong(path) -> float:
    """Thời lượng (giây) theo ffprobe; 0.0 nếu không đọc được."""
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True, timeout=120, creationflags=CREATE_NO_WINDOW)
        return float(r.stdout.strip() or 0)
    except Exception:
        return 0.0


def thoi_luong_doan(base) -> list[float]:
    """Thời lượng THẬT của từng đoạn video chậm (<đoạn>.mp4) — mốc ghép SRT/audio
    phải theo số này (video nối bằng -c copy xếp đúng từng đoạn nối nhau).
    Đoạn chưa có video thì lấy den_s − tu_s trong sổ."""
    so = doc_so(base) or {"doan": []}
    ra = []
    for d, C in zip(so["doan"], cac_doan(base)):
        t = thoi_luong(f"{C}.mp4")
        ra.append(t if t > 0 else float(d["den_s"]) - float(d["tu_s"]))
    return ra


def _concat_list(parts, list_path: Path) -> None:
    # concat demuxer: đường dẫn bọc nháy đơn, nháy đơn trong tên escape thành '\''.
    lines = []
    for p in parts:
        s = str(Path(p).resolve()).replace("\\", "/").replace("'", "'\\''")
        lines.append(f"file '{s}'")
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def noi_video(parts, dst) -> bool:
    """Nối các mp4 cùng chuẩn bằng concat demuxer, -c copy (không encode lại)."""
    parts = [Path(p) for p in parts]
    thieu = [p.name for p in parts if not p.is_file()]
    if thieu:
        print(f"❌ Thiếu đoạn để nối: {', '.join(thieu)}")
        return False
    # 04/12/2026: đoạn có file nhưng ffprobe không đọc được (mp4 cụt vì render bị dừng
    # giữa chừng) → nói rõ đoạn nào, thay vì chỉ "ffmpeg nối video lỗi".
    hong = [p.name for p in parts if thoi_luong(p) <= 0]
    if hong:
        print(f"❌ Đoạn HỎNG (ffprobe không đọc được, thường do render bị dừng giữa chừng): "
              f"{', '.join(hong)} — chạy lại bước ① sẽ tự render lại đoạn đó.")
        return False
    dst = Path(dst)
    lst = dst.with_name(f"~noi_{os.getpid()}.txt")
    tmp = dst.with_name(f"~noi_{os.getpid()}{dst.suffix}")
    try:
        _concat_list(parts, lst)
        r = subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                            "-c", "copy", "-movflags", "+faststart",
                            "-loglevel", "error", str(tmp)])
        if r.returncode != 0 or not tmp.is_file():
            print("❌ ffmpeg nối video lỗi.")
            return False
        os.replace(tmp, dst)
        print(f"🔗 Đã nối {len(parts)} đoạn → {dst.name}  ({thoi_luong(dst) / 60:.1f} phút)")
        return True
    finally:
        for p in (lst, tmp):
            try:
                p.unlink()
            except OSError:
                pass


# ── SRT ──────────────────────────────────────────────────────────────────────
def doc_srt(path) -> list[tuple[float, float, str]]:
    """[(start_s, end_s, text)] — text giữ nguyên nhiều dòng."""
    cues = []
    try:
        raw = Path(path).read_text(encoding="utf-8-sig")
    except OSError:
        return cues
    for block in re.split(r"\n\s*\n", raw.strip()):
        lines = [ln for ln in block.splitlines()]
        if len(lines) < 2:
            continue
        m = _SRT_TIME.search(lines[1]) or _SRT_TIME.search(lines[0])
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        s = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        e = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        i = 2 if _SRT_TIME.search(lines[1]) else 1
        cues.append((s, e, "\n".join(lines[i:]).strip()))
    return cues


def fmt_srt_time(t: float) -> str:
    ms = int(round(max(t, 0) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def ghi_srt(cues, path) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for n, (s, e, t) in enumerate(cues, 1):
            f.write(f"{n}\n{fmt_srt_time(s)} --> {fmt_srt_time(e)}\n{t}\n\n")


def noi_srt(parts, dst, dai: list[float]) -> bool:
    """Nối SRT các đoạn: mốc giờ đoạn k cộng tổng thời lượng các đoạn trước."""
    parts = [Path(p) for p in parts]
    thieu = [p.name for p in parts if not p.is_file()]
    if thieu:
        print(f"❌ Thiếu SRT để nối: {', '.join(thieu)}")
        return False
    cues, offset = [], 0.0
    for p, d in zip(parts, dai):
        cues += [(s + offset, e + offset, t) for s, e, t in doc_srt(p)]
        offset += d
    ghi_srt(cues, dst)
    print(f"🔗 Đã nối {len(parts)} SRT → {Path(dst).name}  ({len(cues)} câu)")
    return True


# ── Audio tổng (wav) ─────────────────────────────────────────────────────────
def noi_wav(parts, dst, dai: list[float]) -> bool:
    """Nối audio tổng các đoạn: mỗi đoạn CẮT/ĐỆM đúng bằng thời lượng đoạn video
    (audio bước ③ dài hơn video ~1 giây đệm) rồi ghi nối tiếp — khớp video đã nối."""
    import numpy as np
    import soundfile as sf

    parts = [Path(p) for p in parts]
    thieu = [p.name for p in parts if not p.is_file()]
    if thieu:
        print(f"❌ Thiếu audio để nối: {', '.join(thieu)}")
        return False
    sr = sf.info(str(parts[0])).samplerate
    dst = Path(dst)
    tmp = dst.with_name(f"~noi_{os.getpid()}.wav")
    try:
        with sf.SoundFile(str(tmp), "w", samplerate=sr, channels=1, subtype="PCM_16") as out:
            for p, d in zip(parts, dai):
                data, sr2 = sf.read(str(p), dtype="float32")
                if sr2 != sr:
                    print(f"❌ {p.name} có sample rate {sr2} ≠ {sr} — không nối được.")
                    return False
                if data.ndim > 1:
                    data = data.mean(axis=1)
                n = int(round(d * sr))
                if len(data) >= n:
                    data = data[:n]
                else:
                    data = np.concatenate([data, np.zeros(n - len(data), dtype="float32")])
                out.write(data)
        os.replace(tmp, dst)
        print(f"🔗 Đã nối {len(parts)} audio → {dst.name}  ({sum(dai) / 60:.1f} phút)")
        return True
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


# ── timeline.json của bước ③ ─────────────────────────────────────────────────
def noi_timeline(parts, dst, dai: list[float], srt_name: str) -> bool:
    """Gộp <đoạn>_vi_timeline.json: cộng mốc ms, đánh lại id — trang 🎞 xem cả bài."""
    cues, offset_ms, overlaps, end_us = [], 0, 0, 0
    for p, d in zip(parts, dai):
        try:
            tl = json.loads(Path(p).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print(f"⚠️ Không đọc được {Path(p).name} — bỏ qua timeline gộp.")
            return False
        for c in tl.get("cues", []):
            c = dict(c)
            c["id"] = len(cues) + 1
            for k in ("srt_start_ms", "start_ms"):
                c[k] = int(c.get(k, 0)) + offset_ms
            cues.append(c)
        overlaps += int(tl.get("remaining_overlaps", 0))
        offset_ms += int(round(d * 1000))
        end_us += int(round(d * 1_000_000))
    Path(dst).write_text(json.dumps({
        "srt": srt_name, "timeline_end_us": end_us,
        "remaining_overlaps": overlaps, "cues": cues,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"🔗 Đã gộp timeline {len(parts)} đoạn → {Path(dst).name}")
    return True


# ── VIDEO HOÀN THÀNH để riêng (05/12/2026) ────────────────────────────────────
# User: "video done thì để riêng ra khỏi các file rác cho dễ tìm — 1 thư mục gốc có tất
# cả các file của 1 video, cả video 3p, trong đó có file done". Bước ④ dựng xong thì
# chay_doan đưa <tên>_x0.8_sub.mp4 (hoặc _doc.mp4) vào output/<tên>/DONE/ — thư mục đó
# chỉ có video thành phẩm. Bản thử 3 phút nằm output/<tên>/thu3p/ (web/steps.base_for),
# KHÔNG vào DONE. Mọi chỗ đọc video thành phẩm đi qua video_xong(): DONE trước, không
# có thì chỗ cũ (kết quả dựng trước 05/12).
DONE_TEN = "DONE"
THU_TEN = "thu3p"
THU_DUOI = ("_thu3p", "_thu60")
_XTAG_DONE = re.compile(r"_x\d+(?:\.\d+)?")


def la_thu(base) -> bool:
    """Gốc là BẢN THỬ (…_thu3p_x0.8 / …_thu60_x0.8)? — thử thì không vào DONE."""
    ten = Path(base).name
    tags = list(_XTAG_DONE.finditer(ten))
    goc = ten[:tags[-1].start()] if tags else ten
    return goc.lower().endswith(THU_DUOI)


THU_XONG = "BAN_THU_XONG"       # 06/12/2026 (user): bản thử 3 phút ĐÃ DỰNG ④ mang tên riêng dễ nhận


def ten_thu_xong(base) -> str:
    """Tên file bản thử đã dựng ④ của gốc thử `base`: "BAN_THU_XONG_x0.8.mp4" (tốc độ lấy từ tag
    _x… của gốc; không tag → "BAN_THU_XONG.mp4") — nằm cùng thư mục thu3p/, nổi bật giữa đống
    video_thu3p_x0.8_*.srt/.wav/.ass (user: "đặt tên dễ nhận biết khác với các file khác")."""
    tags = list(_XTAG_DONE.finditer(Path(base).name))
    return f"{THU_XONG}{tags[-1].group(0) if tags else ''}.mp4"


_BAN_CU_RE = re.compile(r"_v(\d+)\.mp4$", re.I)


def giu_ban_thu_cu(dst) -> Path | None:
    """14/12/2026 (user: "làm lại đoạn thử thì đoạn thử cũ không cần xoá đi mà đặt tên là v1 v2
    v3… cho các bản sau"): bản thử đã dựng `dst` (BAN_THU_XONG_x0.8.mp4) sắp bị bản mới thay →
    đổi tên nó thành BAN_THU_XONG_x0.8_v<N>.mp4, N = số lớn nhất đang có + 1 (v1 là bản cũ nhất).
    Gọi đúng lúc bản mới vừa dựng xong — trong lúc làm lại, bản cũ vẫn xem được dưới tên cũ.
    Không đổi được (đang mở…) thì chép sang tên vN, bản gốc để bên dưới ghi đè. None = không có bản cũ."""
    dst = Path(dst)
    if not dst.is_file():
        return None
    goc = dst.stem
    so = [int(m.group(1)) for p in dst.parent.glob(f"{goc}_v*.mp4")
          if (m := _BAN_CU_RE.search(p.name)) and p.name[:-len(m.group(0))] == goc]
    cu = dst.with_name(f"{goc}_v{max(so, default=0) + 1}.mp4")
    try:
        os.replace(dst, cu)
    except OSError:
        try:
            shutil.copy2(dst, cu)
        except OSError as e:
            print(f"⚠️ Không giữ được bản thử cũ {dst.name} ({e}) — bản mới sẽ ghi đè.")
            return None
    print(f"🗂 Bản thử cũ giữ lại: {cu.name}")
    return cu


def thu_xong(base) -> Path | None:
    """File bản thử đã dựng ④ của gốc thử `base`: tên mới BAN_THU_XONG_x….mp4, không có thì tên
    cũ <gốc>_sub.mp4 (bản thử dựng trước 06/12/2026); không có gì → None."""
    B = Path(base)
    for p in (B.parent / ten_thu_xong(B), B.with_name(B.name + "_sub.mp4")):
        if p.is_file():
            return p
    return None


def ten_done(base, hau: str = "_sub.mp4") -> str:
    """Tên file trong DONE/ của thành phẩm <gốc><hau>: gốc kiểu mới → tên cố định dễ hiểu
    (TEN_DONE: _sub.mp4 → youtube.mp4, _1h.mp4 → tiktok.mp4, _short.mp4 → short.mp4);
    gốc kiểu cũ → <tên>_x0.8<hau> như trước."""
    B = Path(base)
    if kieu_moi(B.name):
        return TEN_DONE.get(hau) or hau.lstrip("_")
    return B.name + hau


def video_xong(base, hau: str = "_sub.mp4") -> Path | None:
    """Video thành phẩm của gốc `base` (…/<tên>_x0.8 | …/video_x0.8): DONE/<ten_done>, rồi
    DONE/<gốc><hau>, không có thì <gốc><hau> cạnh đồ trung gian (bố cục cũ). None = chưa dựng."""
    B = Path(base)
    for p in (B.parent / DONE_TEN / ten_done(B, hau), B.parent / DONE_TEN / (B.name + hau),
              B.with_name(B.name + hau)):
        if p.is_file():
            return p
    return None


def don_vao_done(base, hau: str = "_sub.mp4") -> Path | None:
    """Đưa <B><hau> vừa dựng vào DONE/ cùng thư mục (tên theo ten_done); bản thử để nguyên.
    Trả đường dẫn cuối cùng (None = không có file). Không đưa được (file đang mở…) thì để chỗ cũ."""
    B = Path(base)
    src = B.with_name(B.name + hau)
    if la_thu(B):
        # Bản thử: không vào DONE/ nhưng ④ xong thì đổi sang tên riêng dễ nhận (06/12/2026).
        if hau != "_sub.mp4":
            return src if src.is_file() else None
        dst = B.parent / ten_thu_xong(B)
        if not src.is_file():
            return dst if dst.is_file() else None
        giu_ban_thu_cu(dst)
        try:
            os.replace(src, dst)
            print(f"🧪 Bản thử đã dựng → {dst.name}")
            return dst
        except OSError as e:
            print(f"⚠️ Không đổi được tên {src.name} → {dst.name} ({e}) — để nguyên.")
            return src
    dst = B.parent / DONE_TEN / ten_done(B, hau)
    if not src.is_file():
        return dst if dst.is_file() else None
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.replace(src, dst)
        print(f"📦 Video hoàn thành → {DONE_TEN}/{dst.name}")
        return dst
    except OSError as e:
        print(f"⚠️ Không đưa được {src.name} vào {DONE_TEN}/ ({e}) — để nguyên chỗ cũ.")
        return src
