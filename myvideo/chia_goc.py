# -*- coding: utf-8 -*-
"""chia_goc.py — CẮT VIDEO GỐC DÀI thành các đoạn ~N phút TRƯỚC khi chạy bước ① (06/12/2026).

    chia_goc.py <video gốc> --out-dir <thư mục của video> --phut 60 --speed 0.8 --lang zh

Vì sao (user): bài 10 tiếng chạy bước ① nguyên khối thì audio cả bài nằm trong RAM, lỗi
giữa chừng mất cả bước; cắt gốc trước thành từng video ~1 giờ rồi MỖI ĐOẠN chạy trọn
①②③④ như một video riêng, xong hết mới ghép — hỏng đoạn nào làm lại đoạn đó.

Cắt ở đâu: chia đều N = round(tổng/N phút) phần (doan.ke_hoach_goc); quanh mỗi mốc ±2,5
phút tìm KHOẢNG LẶNG dài nhất (ffmpeg silencedetect, chỉ giải mã audio nên nhanh), lấy
giữa khoảng lặng, rồi DÍNH VÀO KEYFRAME gần nhất để cắt -c copy (không encode lại, 10
tiếng cắt vài phút). "Xấp xỉ" là đủ: đoạn 55–65 phút bình thường, câu không bị bổ đôi
vì mốc nằm trong khoảng lặng (lệch tới keyframe thường dưới 2 giây).

Ra:  <out-dir>/goc/doan01.mp4 … doanNN.mp4   (đoạn đã có và đọc được thì bỏ qua — chạy lại là tiếp)
     <out-dir>/video_x<speed>_doan.json       sổ đoạn cho chay_doan.py / web (doan.ghi_so, chia_goc=true)
Mã thoát: 0 xong · 1 lỗi ffmpeg · 2 tham số/đầu vào sai · 3 video ngắn, không cần chia (không ghi gì).
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except Exception:
        pass

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import doan  # noqa: E402

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CUA_SO = 150.0          # tìm khoảng lặng trong ±150 s quanh mốc mục tiêu
LANG_TOI_THIEU = 0.4    # khoảng lặng ngắn hơn ngần này giây không tính
NGUONG_DB = -35         # dưới mức này coi là im
_SIL = re.compile(r"silence_(start|end): ([0-9.]+)")


def _chay(cmd: list[str], timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, creationflags=CREATE_NO_WINDOW)


def khoang_lang(src: str, tu: float, dai: float) -> list[tuple[float, float]]:
    """Các khoảng lặng [(start, end)] (giây tuyệt đối) trong cửa sổ [tu, tu+dai] của `src`."""
    r = _chay(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{max(0.0, tu):.3f}", "-t", f"{dai:.3f}",
               "-i", src, "-vn", "-af", f"silencedetect=noise={NGUONG_DB}dB:d={LANG_TOI_THIEU}",
               "-f", "null", "-"])
    ra, bat_dau = [], None
    for loai, gia in _SIL.findall(r.stderr or ""):
        t = float(gia) + max(0.0, tu)
        if loai == "start":
            bat_dau = t
        elif bat_dau is not None:
            ra.append((bat_dau, t))
            bat_dau = None
    if bat_dau is not None:                      # im tới hết cửa sổ
        ra.append((bat_dau, tu + dai))
    return ra


def chon_moc_lang(src: str, muc: float, cua_so: float = CUA_SO) -> float:
    """Mốc cắt gần `muc` nhất nằm GIỮA khoảng lặng dài nhất trong ±cua_so; không có → muc."""
    ds = khoang_lang(src, muc - cua_so, 2 * cua_so)
    if not ds:
        return muc
    # Dài nhất trước; dài bằng nhau (hiếm) thì gần mốc hơn.
    a, b = max(ds, key=lambda x: (round(x[1] - x[0], 2), -abs((x[0] + x[1]) / 2 - muc)))
    return (a + b) / 2


def keyframe_gan(src: str, t: float, ban_kinh: float = 8.0) -> float | None:
    """Mốc keyframe (giây) của luồng hình gần `t` nhất trong ±ban_kinh; None nếu không có."""
    r = _chay(["ffprobe", "-v", "error", "-select_streams", "v:0", "-skip_frame", "nokey",
               "-read_intervals", f"{max(0.0, t - ban_kinh):.3f}%{t + ban_kinh:.3f}",
               "-show_entries", "frame=pts_time,pkt_pts_time,best_effort_timestamp_time",
               "-of", "csv=p=0", src])
    moc = []
    for dong in (r.stdout or "").splitlines():
        for o in dong.split(","):
            o = o.strip()
            if o and o not in ("N/A",):
                try:
                    moc.append(float(o))
                except ValueError:
                    pass
                break
    if not moc:
        return None
    return min(moc, key=lambda k: abs(k - t))


def cat_doan(src: str, tu: float, den: float, dst: Path) -> bool:
    """Cắt [tu, den) của `src` ra `dst` bằng -c copy (tu nên là keyframe). Ghi file tạm
    "~<tên>" rồi đổi tên — ⏹ Dừng giữa chừng không để lại mp4 cụt mang tên thật."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name("~" + dst.name)
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-stats",
           "-ss", f"{tu:.3f}", "-i", src, "-t", f"{den - tu:.3f}",
           "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", "-avoid_negative_ts", "make_zero",
           "-movflags", "+faststart", str(tmp)]
    try:
        rc = subprocess.run(cmd, creationflags=CREATE_NO_WINDOW).returncode
        if rc != 0 or not tmp.is_file() or doan.thoi_luong(tmp) <= 0:
            print(f"❌ ffmpeg cắt {dst.name} lỗi (mã {rc}).")
            return False
        os.replace(tmp, dst)
        return True
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def tim_moc(src: str, tong: float, phut: float, cua_so: float = CUA_SO) -> list[float]:
    """Các mốc cắt thật [0, m1, …, tổng] từ kế hoạch chia đều → khoảng lặng → keyframe."""
    kh = doan.ke_hoach_goc(tong, phut)
    moc = [0.0]
    for _tu, den in kh[:-1]:
        lang = chon_moc_lang(src, den, cua_so)
        k = keyframe_gan(src, lang)
        m = k if k is not None else lang
        if m <= moc[-1] + 60:                    # không để đoạn ngắn hơn 1 phút
            m = den
        print(f"   ✂ mốc {den / 60:.1f} phút → khoảng lặng {lang / 60:.2f} → keyframe {m / 60:.2f} phút"
              + ("" if k is not None else " (không thấy keyframe gần, cắt tại khoảng lặng)"))
        moc.append(m)
    moc.append(tong)
    return moc


def main() -> int:
    ap = argparse.ArgumentParser(description="Cắt video gốc dài thành đoạn ~N phút tại khoảng lặng, -c copy.")
    ap.add_argument("media", help="video gốc")
    ap.add_argument("--out-dir", required=True, help="thư mục riêng của video trong output")
    ap.add_argument("--phut", type=float, default=60.0, help="cỡ đoạn mong muốn (phút gốc), mặc định 60")
    ap.add_argument("--speed", type=float, default=0.8, help="tốc độ làm chậm sẽ dùng ở bước ① (đặt tên sổ _x0.8_doan.json)")
    ap.add_argument("--lang", default="zh")
    ap.add_argument("--ten", default=doan.TEN_PHIM, help=f"tên gốc cả bài trong sổ (mặc định {doan.TEN_PHIM})")
    ap.add_argument("--ep", action="store_true", help="cắt dù video ngắn (N=1 vẫn ghi sổ) — chỉ để thử")
    a = ap.parse_args()

    src = a.media
    if not os.path.isfile(src):
        print(f"❌ Không thấy file nguồn: {src}")
        return 2
    tong = doan.thoi_luong(src)
    if tong <= 0:
        print(f"❌ ffprobe không đọc được thời lượng: {src}")
        return 2
    kh = doan.ke_hoach_goc(tong, a.phut)
    if len(kh) < 2 and not a.ep:
        print(f"ℹ Video {tong / 60:.1f} phút < 1,5 × {a.phut:g} phút — không cần cắt gốc, chạy nguyên khối.")
        return 3
    out_dir = Path(a.out_dir)
    g = out_dir / doan.GOC_TEN
    tag = f"_x{a.speed:g}"
    base = out_dir / f"{a.ten}{tag}"
    n = len(kh)
    print(f"✂ Video gốc {tong / 60:.1f} phút → cắt {n} đoạn ~{a.phut:g} phút vào {g.name}/ "
          f"(tại khoảng lặng gần mốc, dính keyframe, -c copy không encode lại).")

    # Mốc cắt: dùng lại của sổ cũ nếu đủ N đoạn (chạy lại không dò lại, không cắt lệch đoạn đã có).
    so_cu = doan.doc_so(base)
    moc = None
    if so_cu and so_cu.get("chia_goc") and len(so_cu["doan"]) == n \
            and os.path.abspath(so_cu.get("goc") or "") == os.path.abspath(src):
        try:
            moc = [float(so_cu["doan"][0]["tu_goc"])] + [float(d["den_goc"]) for d in so_cu["doan"]]
            print("♻ Dùng lại mốc cắt trong sổ đoạn cũ.")
        except (KeyError, ValueError, TypeError):
            moc = None
    if moc is None:
        moc = tim_moc(src, tong, a.phut)

    so = []
    for k in range(n):
        tu, den = moc[k], moc[k + 1]
        ten_mp4 = f"{doan.TEN_DOAN}{k + 1:02d}.mp4"
        dst = g / ten_mp4
        if dst.is_file() and doan.thoi_luong(dst) > 0:
            print(f"♻ Đã có {doan.GOC_TEN}/{ten_mp4} ({doan.thoi_luong(dst) / 60:.1f} phút) — bỏ qua.")
        else:
            print(f"🎬 Cắt đoạn {k + 1}/{n}: {tu / 60:.1f} → {den / 60:.1f} phút ({(den - tu) / 60:.1f} phút) → {doan.GOC_TEN}/{ten_mp4}", flush=True)
            if not cat_doan(src, tu, den, dst):
                return 1
        so.append({"ten": doan.ten_doan(a.ten, k + 1, tag), "goc": ten_mp4,
                   "tu_goc": round(tu, 3), "den_goc": round(den, 3),
                   # mốc theo video ĐÃ CHẬM (như sổ của cách cũ) để doan.thoi_luong_doan dự phòng
                   "tu_s": round(tu / a.speed, 3), "den_s": round(den / a.speed, 3), "cau": 0})
    p = doan.ghi_so(base, a.speed, os.path.abspath(src), a.lang, so, chia_goc=True, phut=a.phut)
    print(f"💾 Sổ đoạn: {p.name} — {n} đoạn. Mỗi đoạn chạy ①②③④ riêng rồi chay_doan.py --chi-ghep ghép lại.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
