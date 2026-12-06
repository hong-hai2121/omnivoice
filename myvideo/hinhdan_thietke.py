# -*- coding: utf-8 -*-
"""hinhdan_thietke.py — Vẽ bộ HÌNH DÁN che logo cho bước ④ (06/12/2026).

User: "thêm các hình dán ngang dọc 3 đến 5 mẫu có chữ kêu gọi live và đăng ký kênh để che
đi chỗ muốn che; kéo thả vào phần chỉnh trước; áp dụng cho toàn bộ video". Hình dán là PNG
nền trong suốt, bước ④ (video_gansub_cung.py --hinhdan FILE:x:y:w) đè lên hình SUỐT CẢ BÀI
ngay sau lớp che mờ và trước khi phóng, nên che được logo/watermark của video gốc; khung 🎛
Chỉnh trước cho chọn mẫu, kéo dời, kéo góc đổi cỡ (web/chinhtruoc.py hinhdan).

Năm mẫu, ra myvideo/hinhdan/ (cỡ gốc lớn, bước ④ thu về cỡ user kéo):
    live_ngang.png     960×240   ● LIVE | ĐĂNG KÝ KÊNH / <tên kênh>
    dangky_ngang.png   960×240   🔔 ĐĂNG KÝ KÊNH / <tên kênh>  ▶
    tuongtac_ngang.png 1100×170  ♥ THÍCH · 🔔 ĐĂNG KÝ · 💬 BÌNH LUẬN
    dangky_doc.png     280×960   🔔 / ĐĂNG / KÝ / KÊNH / <tên kênh>
    live_doc.png       280×960   ● / LIVE (xoay dọc) / ĐĂNG KÝ
Bảng màu lấy từ kenh_thietke.BANG_MAU (tim mặc định — khớp mascot hải cẩu tím), chữ
BeVietnamPro-Black (đủ dấu), chữ LIVE font Anton. Vẽ ở độ phân giải gấp đôi rồi thu về.

Chạy:  venv\\Scripts\\python myvideo\\hinhdan_thietke.py [--ten "Hải Cẩu VietSub"] [--mau tim|xanh] [--force]
Web gọi ve_tat_ca(ten, mau) khi thư mục chưa có mẫu / bấm 🎨 Vẽ lại mẫu.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except Exception:
        pass

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))
import kenh_thietke as kt  # noqa: E402  (BANG_MAU, FONT_DIR)

HINHDAN_DIR = SCRIPT_DIR / "hinhdan"
FONT_CHU = kt.FONT_DIR / "BeVietnamPro-Black.ttf"
FONT_LIVE = kt.FONT_DIR / "Anton-Regular.ttf"
SS = 2
DO = (225, 29, 72, 255)          # đỏ LIVE
TRANG = (255, 255, 255, 255)
TEN_MAC_DINH = "Hải Cẩu VietSub"
MAU_TEN = ["live_ngang.png", "dangky_ngang.png", "tuongtac_ngang.png", "dangky_doc.png", "live_doc.png"]


def _font(p: Path, px: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(str(p), px)
    except OSError:
        return ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", px)


def _gradient(w: int, h: int, c1, c2, ngang=False) -> Image.Image:
    g = Image.new("RGBA", (w, h))
    px = g.load()
    n = (w if ngang else h) or 1
    for i in range(n):
        t = i / max(1, n - 1)
        c = tuple(int(c1[k] + (c2[k] - c1[k]) * t) for k in range(4))
        if ngang:
            for y in range(h):
                px[i, y] = c
        else:
            for x in range(w):
                px[x, i] = c
    return g


def _nen(w: int, h: int, bm: dict, bo: int) -> Image.Image:
    """Nền pill/thẻ bo góc: chuyển sắc tím, viền sáng mảnh, bóng mờ phía dưới."""
    anh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bong = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(bong).rounded_rectangle((6 * SS, 8 * SS, w - 6 * SS, h - 2 * SS), bo, fill=(0, 0, 0, 120))
    bong = bong.filter(ImageFilter.GaussianBlur(6 * SS))
    anh.alpha_composite(bong)
    grad = _gradient(w, h, bm["khoi"], bm["vien_tren"])
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((4 * SS, 4 * SS, w - 4 * SS, h - 6 * SS), bo, fill=255)
    anh.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(anh)
    d.rounded_rectangle((4 * SS, 4 * SS, w - 4 * SS, h - 6 * SS), bo, outline=bm["vach"], width=3 * SS)
    d.rounded_rectangle((7 * SS, 7 * SS, w - 7 * SS, h - 9 * SS), max(1, bo - 3 * SS),
                        outline=(255, 255, 255, 70), width=1 * SS)
    return anh


def _chu(d: ImageDraw.ImageDraw, xy, text: str, font, fill=TRANG, vien=(29, 2, 52, 255), anchor="la", stroke=None):
    s = stroke if stroke is not None else max(2, font.size // 14)
    d.text(xy, text, font=font, fill=fill, anchor=anchor, stroke_width=s, stroke_fill=vien)


def _chuong(d: ImageDraw.ImageDraw, cx: int, cy: int, r: int, mau=TRANG, vien=(29, 2, 52, 255)):
    """Cái chuông 🔔 vẽ tay: thân (pieslice + hình thang), đế, quả lắc."""
    s = max(2, r // 10)
    d.pieslice((cx - r, cy - r, cx + r, cy + r), 180, 360, fill=mau, outline=vien, width=s)
    d.polygon([(cx - r, cy), (cx + r, cy), (cx + int(r * 1.25), cy + int(r * 0.9)),
               (cx - int(r * 1.25), cy + int(r * 0.9))], fill=mau, outline=vien)
    d.rounded_rectangle((cx - int(r * 1.3), cy + int(r * 0.8), cx + int(r * 1.3), cy + int(r * 1.05)),
                        r // 5, fill=mau, outline=vien, width=s)
    d.ellipse((cx - r // 3, cy + int(r * 1.0), cx + r // 3, cy + int(r * 1.5)), fill=mau, outline=vien, width=s)
    d.rounded_rectangle((cx - r // 5, cy - int(r * 1.25), cx + r // 5, cy - r + s), r // 6, fill=mau, outline=vien, width=s)


def _cham_do(d: ImageDraw.ImageDraw, cx: int, cy: int, r: int):
    d.ellipse((cx - int(r * 1.45), cy - int(r * 1.45), cx + int(r * 1.45), cy + int(r * 1.45)), fill=(225, 29, 72, 90))
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=DO, outline=TRANG, width=max(2, r // 6))


def _tim(d: ImageDraw.ImageDraw, cx: int, cy: int, r: int, mau=DO, vien=(29, 2, 52, 255)):
    d.ellipse((cx - r, cy - r, cx, cy), fill=mau, outline=vien, width=max(2, r // 8))
    d.ellipse((cx, cy - r, cx + r, cy), fill=mau, outline=vien, width=max(2, r // 8))
    d.polygon([(cx - r, cy - r // 3), (cx + r, cy - r // 3), (cx, cy + r)], fill=mau, outline=vien)
    d.polygon([(cx - r + max(2, r // 8), cy - r // 3), (cx + r - max(2, r // 8), cy - r // 3), (cx, cy + r - max(2, r // 8))], fill=mau)


def _bong_noi(d: ImageDraw.ImageDraw, cx: int, cy: int, r: int, mau=TRANG, vien=(29, 2, 52, 255)):
    s = max(2, r // 8)
    d.rounded_rectangle((cx - int(r * 1.4), cy - r, cx + int(r * 1.4), cy + int(r * 0.6)), r // 2, fill=mau, outline=vien, width=s)
    d.polygon([(cx - r // 2, cy + int(r * 0.5)), (cx - r // 6, cy + int(r * 0.5)), (cx - int(r * 0.8), cy + int(r * 1.1))], fill=mau, outline=vien)
    for k in (-1, 0, 1):
        d.ellipse((cx + k * r // 2 - r // 8, cy - r // 5 - r // 8, cx + k * r // 2 + r // 8, cy - r // 5 + r // 8), fill=vien)


def _tam_giac(d: ImageDraw.ImageDraw, cx: int, cy: int, r: int, mau=TRANG, vien=(29, 2, 52, 255)):
    d.polygon([(cx - r // 2, cy - r), (cx - r // 2, cy + r), (cx + r, cy)], fill=mau, outline=vien)


def _thu(img: Image.Image) -> Image.Image:
    return img.resize((img.width // SS, img.height // SS), Image.LANCZOS)


def _vua(text: str, font_path: Path, max_w: int, px: int, toi: int) -> ImageFont.FreeTypeFont:
    """Font lớn nhất (≤ px, ≥ toi) để `text` nằm gọn trong max_w."""
    d = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
    while px > toi:
        f = _font(font_path, px)
        if d.textlength(text, font=f) <= max_w:
            return f
        px -= 2 * SS
    return _font(font_path, toi)


def ve_live_ngang(ten: str, bm: dict) -> Image.Image:
    W, H = 960 * SS, 240 * SS
    anh = _nen(W, H, bm, H // 2)
    d = ImageDraw.Draw(anh)
    cy = H // 2 - 2 * SS
    _cham_do(d, 70 * SS, cy, 22 * SS)
    f_live = _font(FONT_LIVE, 170 * SS)
    _chu(d, (110 * SS, cy), "LIVE", f_live, anchor="lm", stroke=4 * SS)
    x = 110 * SS + int(d.textlength("LIVE", font=f_live)) + 28 * SS
    d.line([(x, 40 * SS), (x, H - 44 * SS)], fill=(255, 255, 255, 110), width=3 * SS)
    x += 28 * SS
    f1 = _vua("ĐĂNG KÝ KÊNH", FONT_CHU, W - x - 36 * SS, 72 * SS, 40 * SS)
    _chu(d, (x, cy - 40 * SS), "ĐĂNG KÝ KÊNH", f1, anchor="lm")
    f2 = _vua(ten, FONT_CHU, W - x - 36 * SS, 54 * SS, 28 * SS)
    _chu(d, (x, cy + 48 * SS), ten, f2, fill=(246, 225, 228, 255), anchor="lm")
    return _thu(anh)


def ve_dangky_ngang(ten: str, bm: dict) -> Image.Image:
    W, H = 960 * SS, 240 * SS
    anh = _nen(W, H, bm, 40 * SS)
    d = ImageDraw.Draw(anh)
    cy = H // 2 - 2 * SS
    _chuong(d, 92 * SS, cy - 6 * SS, 44 * SS, mau=(255, 212, 0, 255))
    x = 175 * SS
    _tam_giac(d, W - 70 * SS, cy, 36 * SS, mau=DO)
    rong = W - 70 * SS - 60 * SS - x
    f1 = _vua("ĐĂNG KÝ KÊNH", FONT_CHU, rong, 96 * SS, 48 * SS)
    _chu(d, (x, cy - 38 * SS), "ĐĂNG KÝ KÊNH", f1, anchor="lm", stroke=4 * SS)
    f2 = _vua(ten, FONT_CHU, rong, 56 * SS, 28 * SS)
    _chu(d, (x, cy + 56 * SS), ten, f2, fill=(246, 225, 228, 255), anchor="lm")
    return _thu(anh)


def ve_tuongtac_ngang(ten: str, bm: dict) -> Image.Image:
    W, H = 1100 * SS, 170 * SS
    anh = _nen(W, H, bm, H // 2)
    d = ImageDraw.Draw(anh)
    cy = H // 2 - 2 * SS
    muc = [("THÍCH", _tim), ("ĐĂNG KÝ", _chuong), ("BÌNH LUẬN", _bong_noi)]
    # Cỡ chữ lớn nhất mà ba mục + icon + hai chấm ngăn còn lọt trong pill (chừa lề 40px mỗi bên).
    px = 64 * SS
    while True:
        f = _font(FONT_CHU, px)
        rong = [int(d.textlength(t, font=f)) + 90 * SS for t, _ in muc]
        if sum(rong) + 40 * SS * (len(muc) - 1) <= W - 80 * SS or px <= 30 * SS:
            break
        px -= 2 * SS
    x = (W - sum(rong) - 40 * SS * (len(muc) - 1)) // 2
    for (t, icon), r in zip(muc, rong):
        if icon is _chuong:
            icon(d, x + 30 * SS, cy - 4 * SS, 24 * SS, mau=(255, 212, 0, 255))
        else:
            icon(d, x + 30 * SS, cy, 26 * SS)
        _chu(d, (x + 76 * SS, cy), t, f, anchor="lm")
        x += r
        if t != muc[-1][0]:
            d.ellipse((x + 14 * SS, cy - 6 * SS, x + 26 * SS, cy + 6 * SS), fill=(255, 255, 255, 170))
            x += 40 * SS
    return _thu(anh)


def _dong_ten(ten: str, rong: int, f: ImageFont.FreeTypeFont, d: ImageDraw.ImageDraw) -> list[str]:
    dong, hien = [], ""
    for w in ten.split():
        thu = (hien + " " + w).strip()
        if d.textlength(thu, font=f) <= rong or not hien:
            hien = thu
        else:
            dong.append(hien)
            hien = w
    if hien:
        dong.append(hien)
    return dong[:3]


def ve_dangky_doc(ten: str, bm: dict) -> Image.Image:
    W, H = 280 * SS, 960 * SS
    anh = _nen(W, H, bm, 44 * SS)
    d = ImageDraw.Draw(anh)
    cx = W // 2
    _chuong(d, cx, 120 * SS, 52 * SS, mau=(255, 212, 0, 255))
    f = _vua("ĐĂNG", FONT_CHU, W - 50 * SS, 96 * SS, 50 * SS)
    y = 270 * SS
    for t in ("ĐĂNG", "KÝ", "KÊNH"):
        _chu(d, (cx, y), t, f, anchor="mm", stroke=4 * SS)
        y += 118 * SS
    d.line([(60 * SS, y - 40 * SS), (W - 60 * SS, y - 40 * SS)], fill=(255, 255, 255, 110), width=3 * SS)
    f2 = _font(FONT_CHU, 40 * SS)
    for t in _dong_ten(ten, W - 40 * SS, f2, d):
        _chu(d, (cx, y + 10 * SS), t, f2, fill=(246, 225, 228, 255), anchor="mm")
        y += 52 * SS
    _tam_giac(d, cx, H - 110 * SS, 34 * SS, mau=DO)
    return _thu(anh)


def ve_live_doc(ten: str, bm: dict) -> Image.Image:
    W, H = 280 * SS, 960 * SS
    anh = _nen(W, H, bm, 44 * SS)
    d = ImageDraw.Draw(anh)
    cx = W // 2
    _cham_do(d, cx, 90 * SS, 26 * SS)
    # "LIVE" xoay dọc: vẽ ngang trên lớp riêng rồi quay 90°.
    f_live = _font(FONT_LIVE, 190 * SS)
    tw = int(d.textlength("LIVE", font=f_live))
    lop = Image.new("RGBA", (tw + 40 * SS, 230 * SS), (0, 0, 0, 0))
    _chu(ImageDraw.Draw(lop), ((tw + 40 * SS) // 2, 115 * SS), "LIVE", f_live, anchor="mm", stroke=5 * SS)
    lop = lop.rotate(90, expand=True)
    anh.alpha_composite(lop, (cx - lop.width // 2, 150 * SS))
    y = 150 * SS + lop.height + 40 * SS
    d.line([(60 * SS, y - 20 * SS), (W - 60 * SS, y - 20 * SS)], fill=(255, 255, 255, 110), width=3 * SS)
    f = _vua("ĐĂNG KÝ", FONT_CHU, W - 40 * SS, 64 * SS, 36 * SS)
    _chu(d, (cx, y + 30 * SS), "ĐĂNG", f, anchor="mm")
    _chu(d, (cx, y + 100 * SS), "KÝ", f, anchor="mm")
    f2 = _font(FONT_CHU, 34 * SS)
    yy = y + 160 * SS
    for t in _dong_ten(ten, W - 40 * SS, f2, d)[:2]:
        _chu(d, (cx, yy), t, f2, fill=(246, 225, 228, 255), anchor="mm")
        yy += 44 * SS
    return _thu(anh)


MAU_VE = {"live_ngang.png": ve_live_ngang, "dangky_ngang.png": ve_dangky_ngang,
          "tuongtac_ngang.png": ve_tuongtac_ngang, "dangky_doc.png": ve_dangky_doc, "live_doc.png": ve_live_doc}


def ve_tat_ca(ten: str = TEN_MAC_DINH, mau: str = kt.MAU_MAC_DINH, out_dir: Path = HINHDAN_DIR,
              force: bool = True) -> list[Path]:
    bm = kt.BANG_MAU[mau]
    out_dir.mkdir(parents=True, exist_ok=True)
    ra = []
    for ten_file, ham in MAU_VE.items():
        p = out_dir / ten_file
        if p.is_file() and not force:
            ra.append(p)
            continue
        ham(ten.strip() or TEN_MAC_DINH, bm).save(p, "PNG", optimize=True)
        ra.append(p)
    return ra


def danh_sach(out_dir: Path = HINHDAN_DIR) -> list[Path]:
    """Mẫu đang có (mẫu vẽ sẵn theo thứ tự MAU_TEN trước, PNG user bỏ thêm vào thư mục sau)."""
    try:
        co = {p.name: p for p in out_dir.iterdir() if p.suffix.lower() == ".png"}
    except OSError:
        return []
    return [co[n] for n in MAU_TEN if n in co] + sorted(p for n, p in co.items() if n not in MAU_TEN)


def main() -> int:
    ap = argparse.ArgumentParser(description="Vẽ bộ hình dán che logo (LIVE / ĐĂNG KÝ KÊNH).")
    ap.add_argument("--ten", default=TEN_MAC_DINH, help="tên kênh in trên hình dán")
    ap.add_argument("--mau", default=kt.MAU_MAC_DINH, choices=sorted(kt.BANG_MAU))
    ap.add_argument("--out-dir", default=str(HINHDAN_DIR))
    ap.add_argument("--force", action="store_true", help="vẽ lại cả mẫu đã có")
    a = ap.parse_args()
    for p in ve_tat_ca(a.ten, a.mau, Path(a.out_dir), force=a.force or True):
        im = Image.open(p)
        print(f"✅ {p.name}  {im.width}×{im.height}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
