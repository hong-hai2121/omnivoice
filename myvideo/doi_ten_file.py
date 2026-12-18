# -*- coding: utf-8 -*-
"""doi_ten_file.py — Đổi tên file trong output/<tên>/ từ kiểu CŨ (mang tên video tiếng Trung)
sang kiểu MỚI (doan.py, 06/12/2026):

    <tên>_x0.8.*                 → video_x0.8.*          (cả bài: mp4, srt, _vi.srt, _words.json, _doan.json…)
    <tên>_d01_x0.8.*             → doan01_x0.8.*         (từng đoạn, kể cả thư mục _vi_tts)
    thu3p/<tên>_thu3p_x0.8.*     → thu3p/video_thu3p_x0.8.*   (clip gốc <tên>_thu3p.mp4 giữ nguyên)
    DONE/<tên>_x0.8_sub.mp4      → DONE/youtube.mp4
    DONE/<tên>_x0.8_1h.mp4       → DONE/tiktok.mp4
    DONE/<tên>_x0.8_short.mp4    → DONE/short.mp4

Nội dung các file .json nhắc tới tên cũ (sổ đoạn _doan.json: "ten" từng đoạn; _vi_timeline.json:
đường dẫn wav trong _vi_tts) được thay theo. Tên THƯ MỤC video không đổi.

Dùng:
    python doi_ten_file.py                 # XEM TRƯỚC toàn bộ output (không đổi gì)
    python doi_ten_file.py --thuc          # đổi thật
    python doi_ten_file.py --bo "<tên thư mục>" --thuc    # bỏ qua một (vài) video — ví dụ đã đăng xong
    python doi_ten_file.py "<tên thư mục>" --thuc         # chỉ đổi video này

Chỉ chạy khi hàng đợi web KHÔNG chạy (file đang ghi mà đổi tên là hỏng lượt đó)."""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import doan  # noqa: E402

from noi_luu import OUTPUT_DIR  # noqa: E402  (E:\Myvideo, khai báo một chỗ)
_TAG = r"(_x\d+(?:\.\d+)?)"


def _ke_hoach_thu_muc(F: Path) -> tuple[list[tuple[Path, Path]], list[tuple[Path, str]], list[str]]:
    """→ (các cặp (cũ, mới) cần đổi tên, các file json cần thay nội dung (path, text mới), cảnh báo)."""
    T = F.name
    e = re.escape(T)
    re_doan = re.compile(rf"^(~?){e}_d(\d{{2}}){_TAG}(.*)$")
    re_bai = re.compile(rf"^(~?){e}{_TAG}(.*)$")
    re_thu = re.compile(rf"^(~?){e}(_thu3p|_thu60){_TAG}(.*)$")
    re_done = re.compile(rf"^{e}{_TAG}(_sub|_1h|_short|_doc)\.mp4$")
    doi: list[tuple[Path, Path]] = []
    canh: list[str] = []
    done_moi: dict[str, Path] = {}

    def them(p: Path, ten_moi: str) -> None:
        dst = p.with_name(ten_moi)
        if dst.exists() and dst != p:
            canh.append(f"⚠️ {F.name}: đã có {dst.relative_to(F)} — không đổi {p.relative_to(F)}")
            return
        doi.append((p, dst))

    for p in sorted(F.iterdir()):
        n = p.name
        if p.is_dir() and n == doan.DONE_TEN:
            for f in sorted(p.iterdir()):
                m = re_done.match(f.name)
                if not m:
                    continue
                moi = doan.TEN_DONE[m.group(2) + ".mp4"]
                if moi in done_moi:
                    canh.append(f"⚠️ {F.name}: DONE/ có hai bản cùng loại ({done_moi[moi].name} và "
                                f"{f.name}) → chỉ đổi bản đầu, bản sau giữ tên cũ")
                    continue
                done_moi[moi] = f
                them(f, moi)
            continue
        if p.is_dir() and n == doan.THU_TEN:
            for f in sorted(p.iterdir()):
                m = re_thu.match(f.name)
                if m:
                    them(f, f"{m.group(1)}{doan.TEN_PHIM}{m.group(2)}{m.group(3)}{m.group(4)}")
            continue
        m = re_doan.match(n)
        if m:
            them(p, f"{m.group(1)}{doan.TEN_DOAN}{m.group(2)}{m.group(3)}{m.group(4)}")
            continue
        m = re_bai.match(n)
        if m:
            them(p, f"{m.group(1)}{doan.TEN_PHIM}{m.group(2)}{m.group(3)}")
            continue
        if T in n and not (p.is_dir() and n in (doan.DONE_TEN, doan.THU_TEN)):
            canh.append(f"ℹ️ {F.name}: giữ nguyên {n[:60]}… (không theo mẫu nào)")

    # Nội dung json: thay tên cũ → mới (đoạn trước, rồi thử, rồi cả bài — cả bài là tiền tố của hai kia).
    thay = [(re.compile(rf"{e}_d(\d{{2}}){_TAG}"), rf"{doan.TEN_DOAN}\1\2"),
            (re.compile(rf"{e}(_thu3p|_thu60){_TAG}"), rf"{doan.TEN_PHIM}\1\2"),
            (re.compile(rf"{e}{_TAG}"), rf"{doan.TEN_PHIM}\1")]
    json_moi: list[tuple[Path, str]] = []
    for j in F.rglob("*.json"):
        try:
            s = j.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if T not in s:
            continue
        s2 = s
        for rx, rp in thay:
            s2 = rx.sub(rp, s2)
        if s2 != s:
            json_moi.append((j, s2))
    return doi, json_moi, canh


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("thu_muc", nargs="*", help="tên thư mục video trong output (trống = tất cả)")
    ap.add_argument("--bo", action="append", default=[], help="bỏ qua thư mục này (lặp được)")
    ap.add_argument("--thuc", action="store_true", help="đổi thật (mặc định chỉ xem trước)")
    a = ap.parse_args()
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if a.thu_muc:
        cac = [OUTPUT_DIR / t for t in a.thu_muc]
    else:
        cac = sorted(d for d in OUTPUT_DIR.iterdir() if d.is_dir() and not d.name.startswith("_"))
    bo = {b.strip().rstrip("/\\") for b in a.bo}
    tong_doi = tong_json = 0
    for F in cac:
        if not F.is_dir():
            print(f"❌ Không có thư mục: {F}")
            continue
        if F.name in bo:
            print(f"⏭ Bỏ qua (theo --bo): {F.name}")
            continue
        doi, json_moi, canh = _ke_hoach_thu_muc(F)
        if not doi and not json_moi:
            print(f"· {F.name[:50]}: đã kiểu mới / không có gì để đổi")
            continue
        print(f"\n📁 {F.name}")
        for src, dst in doi:
            print(f"   {src.relative_to(F)}\n      → {dst.relative_to(F)}")
        for j, _ in json_moi:
            print(f"   ✎ sửa nội dung {j.relative_to(F)}")
        for c in canh:
            print("   " + c)
        if a.thuc:
            for j, s2 in json_moi:            # sửa nội dung TRƯỚC (đường dẫn còn theo tên cũ)
                j.write_text(s2, encoding="utf-8")
                tong_json += 1
            for src, dst in doi:
                try:
                    os.replace(src, dst)
                    tong_doi += 1
                except OSError as e:
                    print(f"   ❌ Không đổi được {src.name[:50]}: {e}")
        else:
            tong_doi += len(doi)
            tong_json += len(json_moi)
    print(f"\n{'✅ Đã đổi' if a.thuc else '👀 Xem trước:'} {tong_doi} mục, sửa {tong_json} file json"
          + ("" if a.thuc else " — thêm --thuc để đổi thật."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
