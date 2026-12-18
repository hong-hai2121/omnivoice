# -*- coding: utf-8 -*-
"""video_bia.py — BÌA kênh quanh video nguồn, CHỈ của myvoice (16/12/2026, thay video_bia_doc_tao.py).

User xem ảnh thử rồi chốt: "các kiểu trên tôi muốn random, chỉ bỏ cái số 0 mặc định đi thôi". Năm kiểu
(KIEU) dùng chung cho hai bản video của tập:
  • NGANG 1920×1080 — ve_ngang(kiểu, ô): hai bên video khi nguồn hẹp hơn 16:9 (dọc, vuông, 4:3…).
    Bìa vẽ ngay lúc dựng, vừa đúng ô video nên mức phóng nào cũng khớp. video_khung dán đè lên video.
  • DỌC 1080×1920 — nen() + dat_meo() + dong(): video_doc_khung ghép với tiêu đề của tập.
Kiểu 5 không có nền riêng (nền trong suốt): bên dựng lót chính video làm mờ phía dưới.

Kiểu 5 "Nền mờ" TẠM TẮT từ 17/12/2026 (KIEU_TAT — user: "nặng quá, không dùng nữa").

Kiểu của tập = kieu_cua_tap(): xáo theo SỐ TẬP, cứ 4 tập liền nhau đủ 4 kiểu đang bật, hai tập kề không trùng.
Cùng số tập luôn ra cùng kiểu nên khung 🎛 xem trước, video ngang, video dọc và lượt dựng lại đều khớp.

Phong cách theo INTRO kênh: chữ MIMI AUDIO viền dày, tai nghe, hai con mèo cắt từ intro/intro.mp4 (lưu ở
Backbround/meo/; xoá hai file đó thì lần sau tự cắt lại từ intro).

Xem thử:  python scripts/video_bia.py [THƯ_MỤC]     # 5 kiểu × 3 cỡ ô, bản ngang
"""
from __future__ import annotations

import random
import re
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

BASE_DIR = Path(__file__).resolve().parent.parent
FONT = BASE_DIR / "fonts" / "Baloo2-ExtraBold.ttf"
INTRO = BASE_DIR / "intro" / "intro.mp4"
MEO_DIR = BASE_DIR / "Backbround" / "meo"
GIAY_MEO = 2.5                      # khung intro có đủ hai con mèo đứng yên
W, H = 1920, 1080
VANG, NAU, CAM, DO = (253, 203, 46), (43, 24, 16), (238, 112, 40), (226, 38, 54)
BEN_MIN = 16                        # mỗi bên hẹp hơn ngần này px thì không vẽ bìa
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

# số kiểu → tên, nền (trên → dưới; None = trong suốt, lót video mờ), hoạ tiết, màu viền, màu chữ lớn
KIEU = {
    1: dict(ten="Hồng mèo", nen=((255, 243, 248), (249, 190, 212)), hoa="chan", mau=(244, 168, 196, 70),
            vien=NAU, chu=VANG),
    2: dict(ten="Đêm trăng sao", nen=((24, 22, 66), (92, 58, 138)), hoa="sao", mau=(255, 236, 170, 190),
            vien=(14, 12, 40), chu=VANG),
    3: dict(ten="Kem ca rô", nen=((255, 248, 231), (255, 233, 196)), hoa="caro", mau=(240, 190, 130, 60),
            vien=NAU, chu=CAM),
    4: dict(ten="Xanh mây", nen=((214, 240, 255), (150, 208, 240)), hoa="may", mau=(255, 255, 255, 190),
            vien=(22, 48, 84), chu=VANG),
    5: dict(ten="Nền mờ + mèo", nen=None, hoa="", mau=None, vien=NAU, chu=VANG),
}

KIEU_TAT = {5}                      # kiểu không bốc nữa; bỏ số khỏi đây là bật lại


# ── chọn kiểu ─────────────────────────────────────────────────────────────────
def kieu_bat() -> list[int]:
    """Các kiểu đang dùng để bốc cho tập mới."""
    return [k for k in sorted(KIEU) if k not in KIEU_TAT]


def _xao(khoi: int) -> list[int]:
    ds = kieu_bat()
    random.Random(f"mimi-bia-{khoi}").shuffle(ds)
    return ds


def kieu_cua_tap(tap=None) -> int:
    """Kiểu bìa của tập: nhận số tập ("255", 255) hay tên thư mục ("K255 - …"). Không đọc được số
    tập → bốc ngẫu nhiên."""
    m = re.match(r"^[A-Z]*\s*(\d+)(?!\w)", str(tap if tap is not None else "").strip())
    if not m:
        return random.choice(kieu_bat())
    khoi, vt = divmod(int(m.group(1)), len(kieu_bat()))
    ds = _xao(khoi)
    if khoi and ds[0] == _xao(khoi - 1)[-1]:     # không để hai tập kề nhau trùng kiểu ở chỗ nối khối
        ds[0], ds[1] = ds[1], ds[0]
    return ds[vt]


def lot_video_mo(kieu: int) -> bool:
    """Kiểu không có nền riêng → bên dựng phải lót video làm mờ dưới bìa."""
    return KIEU[kieu]["nen"] is None


# ── mèo ───────────────────────────────────────────────────────────────────────
def cat_meo() -> tuple[Image.Image, Image.Image]:
    """(mèo cam, mèo Xiêm) tách nền từ khung intro: nét đen khép kín → lấp ruột → nới viền trắng."""
    from scipy import ndimage
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "m.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(GIAY_MEO), "-i", str(INTRO),
                        "-frames:v", "1", str(f)], check=True, creationflags=NO_WINDOW)
        with Image.open(f) as g:
            im = g.convert("RGB")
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


@lru_cache(maxsize=1)
def meo() -> tuple[Image.Image, Image.Image]:
    """(mèo cam, mèo Xiêm) từ Backbround/meo/; thiếu file thì cắt từ intro rồi lưu lại."""
    ds = [MEO_DIR / "cam.png", MEO_DIR / "xiem.png"]
    if not all(p.is_file() for p in ds):
        hai = cat_meo()
        MEO_DIR.mkdir(parents=True, exist_ok=True)
        for p, im in zip(ds, hai):
            im.save(p)
        return hai
    return tuple(Image.open(p).convert("RGBA") for p in ds)


def dat_meo(im: Image.Image, con: Image.Image, cx: int, day: int, rong: int) -> None:
    """Đặt mèo rộng `rong` px, chân chạm y = day, kèm bóng mềm."""
    m = ImageOps.contain(con, (rong, rong), method=Image.Resampling.LANCZOS)
    bong = Image.new("RGBA", im.size)
    ImageDraw.Draw(bong).ellipse([cx - rong * .46, day - 16, cx + rong * .46, day + 16], fill=(150, 70, 100, 70))
    im.alpha_composite(bong.filter(ImageFilter.GaussianBlur(8)))
    im.alpha_composite(m, (max(0, cx - m.width // 2), max(0, day - m.height)))


# ── chữ, hoạ tiết ─────────────────────────────────────────────────────────────
@lru_cache(maxsize=64)
def chu(n: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), n)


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


def _chan(d: ImageDraw.ImageDraw, x: int, y: int, r: int, mau) -> None:
    d.ellipse([x - r, y - r * .6, x + r, y + r], fill=mau)
    for dx, dy in ((-1.15, -.55), (-.42, -1.2), (.42, -1.2), (1.15, -.55)):
        q = r * .38
        d.ellipse([x + dx * r - q, y + dy * r - q * 1.2, x + dx * r + q, y + dy * r + q * 1.2], fill=mau)


def nen(kieu: int, w: int, h: int) -> Image.Image:
    """Nền kín w×h của kiểu (chuyển màu + hoạ tiết); kiểu 5 → trong suốt."""
    k = KIEU[kieu]
    if k["nen"] is None:
        return Image.new("RGBA", (w, h))
    tren, duoi = (np.array(c) for c in k["nen"])
    t = np.linspace(0, 1, h)[:, None]
    cot = (tren * (1 - t) + duoi * t).astype(np.uint8)
    im = Image.fromarray(np.repeat(cot[:, None, :], w, axis=1)).convert("RGBA")
    lop, mau = Image.new("RGBA", (w, h)), k["mau"]
    d = ImageDraw.Draw(lop)
    if k["hoa"] == "chan":
        for i, y in enumerate(range(50, h, 130)):
            for x in range(80 if i % 2 else 205, w, 250):
                _chan(d, x, y, 16, mau)
    elif k["hoa"] == "sao":
        r = random.Random(7)
        for _ in range(w * h // 9000):
            x, y, q = r.randrange(w), r.randrange(h), r.choice((2, 2, 3, 3, 4, 13))
            if q < 13:
                d.ellipse([x - q, y - q, x + q, y + q], fill=mau)
            else:
                d.polygon([(x, y - q), (x + 4, y - 4), (x + q, y), (x + 4, y + 4),
                           (x, y + q), (x - 4, y + 4), (x - q, y), (x - 4, y - 4)], fill=mau)
    elif k["hoa"] == "caro":
        for x in range(0, w, 96):
            d.rectangle([x, 0, x + 47, h], fill=mau)
        ngang = Image.new("RGBA", (w, h))
        d2 = ImageDraw.Draw(ngang)
        for y in range(0, h, 96):
            d2.rectangle([0, y, w, y + 47], fill=mau)
        lop.alpha_composite(ngang)
    elif k["hoa"] == "may":
        for i, y in enumerate(range(60, h, 210)):
            for x in range(90 if i % 2 else 260, w, 360):
                for dx, dy, q in ((-44, 8, 26), (-14, -10, 36), (24, -2, 32), (52, 12, 22)):
                    d.ellipse([x + dx - q, y + dy - q, x + dx + q, y + dy + q], fill=mau)
                d.rounded_rectangle([x - 66, y + 4, x + 72, y + 34], 15, fill=mau)
    im.alpha_composite(lop)
    return im


def _tai_nghe(im: Image.Image, cx: int, cy: int, w: int) -> None:
    u = w * 4
    s = Image.new("RGBA", (u, u))
    d = ImageDraw.Draw(s)
    d.arc([u * .14, u * .1, u * .86, u * 1.1], 180, 360, fill=NAU, width=int(u * .1))
    for x in (.04, .72):
        d.rounded_rectangle([u * x, u * .52, u * (x + .24), u * .94], u * .09, fill=CAM, outline=NAU, width=int(u * .05))
    s = s.resize((w, w), Image.Resampling.LANCZOS)
    im.alpha_composite(s, (cx - w // 2, cy - w // 2))


def _song(d: ImageDraw.ImageDraw, cx: int, cy: int, vien, n: int = 5) -> None:
    cao = (16, 26, 46, 30, 60, 34, 60, 30, 46, 26, 16)
    for i, h in enumerate(cao[5 - n:6 + n]):
        x = cx + (i - n) * 26
        d.rounded_rectangle([x - 7, cy - h // 2, x + 7, cy + h // 2], 7,
                            fill=VANG if i % 2 else CAM, outline=vien, width=3)


# ── bản NGANG ─────────────────────────────────────────────────────────────────
def _ben_rong(im: Image.Image, k: dict, ben: int) -> None:
    """Bìa rộng (≥ 330 px mỗi bên): tên kênh + bong bóng + nút Đăng ký + hai mèo lớn."""
    t, p, vien = ben // 2, W - ben // 2, k["vien"]
    rong_meo = min(450, ben - 130)
    _tai_nghe(im, t, 115, 170)
    dong(im, "MIMI", t, 270, 172, k["chu"], vien, 15, 10, ben - 70)
    dong(im, "AUDIO", t, 428, 150, k["chu"], vien, 14, 10, ben - 70)
    _song(ImageDraw.Draw(im), t, 555, vien)
    d, x0 = ImageDraw.Draw(im), W - ben
    le = max(40, min(90, (ben - 470) // 2 + 40))
    d.rounded_rectangle([x0 + le, 90, W - le, 350], 56, fill="white", outline=vien, width=7)
    d.polygon([(p - 50, 345), (p + 34, 345), (p - 64, 425)], fill="white")
    d.line([(p - 50, 347), (p - 64, 425), (p + 34, 347)], fill=vien, width=7, joint="curve")
    loi = ("Nghe hay thì", "đăng ký nha~")
    co = min(vua(s, 66, ben - 2 * le - 56) for s in loi)
    for s, y in zip(loi, (172, 268)):
        d.text((p, y), s, font=chu(co), fill=vien, anchor="mm")
    d.rounded_rectangle([x0 + le + 24, 450, W - le - 24, 576], 63, fill=vien)
    d.rounded_rectangle([x0 + le + 30, 450, W - le - 30, 564], 57, fill=DO, outline=vien, width=7)
    d.text((p, 509), "ĐĂNG KÝ", font=chu(vua("ĐĂNG KÝ", 68, ben - 2 * le - 120)), fill="white", anchor="mm")
    dat_meo(im, meo()[0], t, 1025, rong_meo)
    dat_meo(im, meo()[1], p, 1025, rong_meo)


def _ben_hep(im: Image.Image, k: dict, ben: int) -> None:
    """Bìa hẹp (4:3…): chữ xếp dọc, mèo nhỏ. Dưới 150 px chỉ còn hoạ tiết và mèo."""
    t, p, vien = ben // 2, W - ben // 2, k["vien"]
    if ben >= 150:
        _tai_nghe(im, t, 115, min(170, ben - 60))
        dong(im, "MIMI", t, 250, 172, k["chu"], vien, 9, 10, ben - 16)
        dong(im, "AUDIO", t, 330, 150, k["chu"], vien, 9, 10, ben - 16)
        _song(ImageDraw.Draw(im), t, 430, vien, 3 if ben >= 200 else 2)
        for i, s in enumerate(("Nghe", "hay thì", "nhớ")):
            dong(im, s, p, 130 + i * 74, 54, (255, 255, 255), vien, 7, 4, ben - 16)
        d, nua = ImageDraw.Draw(im), min(100, ben // 2 - 8)
        d.rounded_rectangle([p - nua, 360, p + nua, 440], 40, fill=DO, outline=vien, width=6)
        d.text((p, 400), "ĐĂNG KÝ", font=chu(vua("ĐĂNG KÝ", 46, 2 * nua - 34)), fill="white", anchor="mm")
    if ben >= 90:
        dat_meo(im, meo()[0], t, 1025, ben - 24)
        dat_meo(im, meo()[1], p, 1025, ben - 24)


def ve_ngang(kieu: int, o: int) -> Image.Image | None:
    """Bìa 1920×1080 của kiểu, ô video trong suốt rộng `o` px (chẵn) ở giữa; hai bên quá hẹp → None."""
    ben = (W - o) // 2
    if ben < BEN_MIN:
        return None
    k = KIEU[kieu]
    im = nen(kieu, W, H)
    (_ben_rong if ben >= 330 else _ben_hep)(im, k, ben)
    d = ImageDraw.Draw(im)
    d.rectangle([ben, 0, ben + o - 1, H], fill=(0, 0, 0, 0))
    for x in (ben - 8, ben + o):
        d.rectangle([x, 0, x + 7, H], fill=k["vien"])
    return im


if __name__ == "__main__":
    ra = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.gettempdir()) / "video_bia"
    ra.mkdir(parents=True, exist_ok=True)
    for so in KIEU:
        for o in (698, 1080, 1440):
            ve_ngang(so, o).save(ra / f"{so}_{o}.png")
    print(f"Đã vẽ {len(KIEU) * 3} bìa vào {ra}")
