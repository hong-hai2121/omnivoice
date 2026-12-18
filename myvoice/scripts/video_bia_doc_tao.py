# -*- coding: utf-8 -*-
"""video_bia_doc_tao.py — vẽ BÌA HAI BÊN cho video ngang dựng từ video nguồn DỌC (12/12/2026).

Ra: myvoice/Backbround/bia_doc.png (1920×1080, trong suốt ở ô 608×1080 giữa = video 9:16 giữ trọn) — video_khung
dán đè lên video. Phong cách theo INTRO kênh (myvoice/intro/intro.mp4): nền hồng + chân mèo, chữ
MIMI AUDIO vàng viền nâu, tai nghe, hai con mèo (cắt từ chính intro). Muốn dùng bìa khác (vd thiết
kế bằng Canva) thì chỉ cần thay file PNG đó: 1920×1080, ô giữa trong suốt.

Mỗi mức phóng 100/110/115/120 % một bìa (ô video nở theo mức phóng — video_khung.o_bia_doc):
bia_doc.png, bia_doc_110.png, bia_doc_115.png, bia_doc_120.png; chữ, bong bóng, mèo co theo bề rộng bìa.

Chạy:  python scripts/video_bia_doc_tao.py
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
from scipy import ndimage

BASE_DIR = Path(__file__).resolve().parent.parent
RA = BASE_DIR / "Backbround" / "bia_doc.png"
FONT = BASE_DIR / "fonts" / "Baloo2-ExtraBold.ttf"
INTRO = BASE_DIR / "intro" / "intro.mp4"
W, H = 1920, 1080
MUC = {100: 608, 110: 668, 115: 698, 120: 730}   # % phóng → bề rộng ô video giữa (9:16 kín cao × mức)
VANG, NAU, CAM = (253, 203, 46), (43, 24, 16), (238, 112, 40)
DO = (226, 38, 54)
GIAY_MEO = 2.5                      # khung intro có đủ hai con mèo đứng yên


def chu(n: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), n)


def cat_meo() -> tuple[Image.Image, Image.Image]:
    """(mèo cam, mèo Xiêm) tách nền từ khung intro: nét đen khép kín → lấp ruột → nới viền trắng."""
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "m.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(GIAY_MEO), "-i", str(INTRO),
                        "-frames:v", "1", str(f)], check=True)
        im = Image.open(f).convert("RGB")
    a = np.asarray(im).astype(int)
    den = ndimage.binary_closing(a.max(axis=2) < 95, iterations=3)
    nhan, _ = ndimage.label(den)
    dem = np.bincount(nhan.ravel())
    dem[0] = 0
    ra = []
    for i in np.argsort(dem)[-2:]:                       # hai nét lớn nhất = viền hai con mèo
        dac = ndimage.binary_fill_holes(nhan == i)
        # Khe hở dưới bụng / trong vòng đuôi là nền hồng nhạt chứ không phải thân mèo.
        ruot = dac & ~(nhan == i)
        hong = (a[:, :, 0] - a[:, :, 1] > 8) & (a[:, :, 2] - a[:, :, 1] > 2) & (a.min(axis=2) > 170)
        lo, n = ndimage.label(ruot)
        for k in range(1, n + 1):
            v = lo == k
            if v.sum() > 60 and hong[v].mean() > 0.5:
                dac &= ~v
        vien = ndimage.binary_dilation(dac, structure=ndimage.generate_binary_structure(2, 2), iterations=8)
        rgb = np.where(dac[..., None], a, 255).astype(np.uint8)
        al = Image.fromarray((vien * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.2))
        x = Image.fromarray(rgb).convert("RGBA")
        x.putalpha(al)
        ra.append((np.nonzero(dac)[1].mean(), x.crop(al.getbbox())))
    ra.sort(key=lambda t: t[0])
    return ra[0][1], ra[1][1]


def chan_meo(d: ImageDraw.ImageDraw, x: int, y: int, r: int, mau) -> None:
    d.ellipse([x - r, y - r * .6, x + r, y + r], fill=mau)
    for dx, dy in ((-1.15, -.55), (-.42, -1.2), (.42, -1.2), (1.15, -.55)):
        q = r * .38
        d.ellipse([x + dx * r - q, y + dy * r - q * 1.2, x + dx * r + q, y + dy * r + q * 1.2], fill=mau)


def nen(ben: int) -> Image.Image:
    tren, duoi = np.array([255, 243, 248]), np.array([249, 190, 212])
    t = np.linspace(0, 1, H)[:, None]
    cot = (tren * (1 - t) + duoi * t).astype(np.uint8)
    im = Image.fromarray(np.repeat(cot[:, None, :], W, axis=1)).convert("RGBA")
    lop = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(lop)
    for goc in (0, W - ben):
        for i, y in enumerate(range(50, H, 130)):
            for t in ((.12, .5, .88) if i % 2 else (.31, .69)):
                chan_meo(d, goc + round(ben * t), y, 16, (244, 168, 196, 70))
    return Image.alpha_composite(im, lop)


def vua(text: str, co: int, rong: int) -> int:
    """Cỡ chữ ≤ co để `text` không rộng quá `rong` px."""
    while co > 20 and chu(co).getlength(text) > rong:
        co -= 2
    return co


def dong(im: Image.Image, text: str, cx: int, cy: int, co: int, mau, vien, day: int, do: int = 0,
         rong: int = 10 ** 6) -> None:
    """Chữ viền dày kiểu intro; do = độ dày đổ xuống; rong = bề ngang tối đa (co chữ lại)."""
    d = ImageDraw.Draw(im)
    f = chu(vua(text, co, rong - 2 * day))
    for k in range(do, -1, -2):
        d.text((cx, cy + k), text, font=f, fill=vien, anchor="mm", stroke_width=day, stroke_fill=vien)
    d.text((cx, cy), text, font=f, fill=mau, anchor="mm")


def tai_nghe(im: Image.Image, cx: int, cy: int, w: int) -> None:
    k = 4
    s = Image.new("RGBA", (w * k, w * k))
    d = ImageDraw.Draw(s)
    u = w * k
    d.arc([u * .14, u * .1, u * .86, u * 1.1], 180, 360, fill=NAU, width=int(u * .1))
    for x in (.04, .72):
        d.rounded_rectangle([u * x, u * .52, u * (x + .24), u * .94], u * .09, fill=CAM, outline=NAU, width=int(u * .05))
    s = s.resize((w, w), Image.Resampling.LANCZOS)
    im.alpha_composite(s, (cx - w // 2, cy - w // 2))


def song(d: ImageDraw.ImageDraw, cx: int, cy: int) -> None:
    for i, h in enumerate((16, 26, 46, 30, 60, 36, 60, 30, 46, 26, 16)):
        x = cx + (i - 5) * 26
        d.rounded_rectangle([x - 7, cy - h // 2, x + 7, cy + h // 2], 7,
                            fill=VANG if i % 2 else CAM, outline=NAU, width=3)


def dat_meo(im: Image.Image, meo: Image.Image, cx: int, day: int, rong: int) -> None:
    m = ImageOps.contain(meo, (rong, rong), method=Image.Resampling.LANCZOS)
    bong = Image.new("RGBA", im.size)
    ImageDraw.Draw(bong).ellipse([cx - rong * .46, day - 16, cx + rong * .46, day + 16], fill=(150, 70, 100, 70))
    im.alpha_composite(bong.filter(ImageFilter.GaussianBlur(8)))
    im.alpha_composite(m, (cx - m.width // 2, day - m.height))


def ve(o: int = 608, meo=None) -> Image.Image:
    """Bìa 1920×1080 với ô video trong suốt rộng `o` ở giữa."""
    ben = (W - o) // 2
    im = nen(ben)
    cam, xiem = meo or cat_meo()
    trai, phai = ben // 2, W - ben // 2
    rong_meo = min(450, ben - 160)
    # Trái: tên kênh + mèo cam (nhìn vào video).
    tai_nghe(im, trai, 115, 170)
    dong(im, "MIMI", trai, 270, 172, VANG, NAU, 15, 10, ben - 70)
    dong(im, "AUDIO", trai, 428, 150, VANG, NAU, 14, 10, ben - 70)
    song(ImageDraw.Draw(im), trai, 555)
    dat_meo(im, cam, trai, 1025, rong_meo)
    # Phải: lời mời + mèo Xiêm (nhìn vào video).
    d, x0 = ImageDraw.Draw(im), W - ben
    le = max(60, min(90, (ben - 470) // 2 + 40))
    d.rounded_rectangle([x0 + le, 90, W - le, 350], 56, fill="white", outline=NAU, width=7)
    d.polygon([(phai - 50, 345), (phai + 34, 345), (phai - 64, 425)], fill="white")
    d.line([(phai - 50, 347), (phai - 64, 425), (phai + 34, 347)], fill=NAU, width=7, joint="curve")
    co = min(vua("Nghe hay thì", 66, ben - 2 * le - 56), vua("đăng ký nha~", 66, ben - 2 * le - 56))
    d.text((phai, 172), "Nghe hay thì", font=chu(co), fill=NAU, anchor="mm")
    d.text((phai, 268), "đăng ký nha~", font=chu(co), fill=NAU, anchor="mm")
    d.rounded_rectangle([x0 + le + 30, 450, W - le - 30, 576], 63, fill=NAU)
    d.rounded_rectangle([x0 + le + 36, 450, W - le - 36, 564], 57, fill=DO, outline=NAU, width=7)
    d.text((phai, 509), "ĐĂNG KÝ", font=chu(vua("ĐĂNG KÝ", 68, ben - 2 * le - 130)), fill="white", anchor="mm")
    dat_meo(im, xiem, phai, 1025, rong_meo)
    # Khoét ô video + viền nâu hai mép.
    d = ImageDraw.Draw(im)
    d.rectangle([ben, 0, ben + o - 1, H], fill=(0, 0, 0, 0))
    for x in (ben - 8, ben + o):
        d.rectangle([x, 0, x + 7, H], fill=NAU)
    return im


if __name__ == "__main__":
    meo = cat_meo()
    for muc, o in MUC.items():
        ra = RA if muc == 100 else RA.with_name(f"{RA.stem}_{muc}.png")
        ve(o, meo).save(ra)
        print(f"Đã vẽ {ra} (phóng {muc}%, ô video {o}px)")
