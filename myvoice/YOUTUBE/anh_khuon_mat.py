# -*- coding: utf-8 -*-
"""Tìm MẶT MÈO trong ảnh để cắt ảnh thumbnail quanh mặt (09/12/2026, user duyệt "hướng 1").

Trước đây ảnh mèo được crop cover lấy TÂM ảnh (ImageOps.fit centering 0,5/0,5) nên ảnh mèo
nằm ngang đặt vào khung đứng của thumbnail ngang hay mất đầu. Nay mỗi ảnh được tính một
ĐIỂM NEO (fx, fy — tỷ lệ 0..1 trên ảnh gốc) và cửa sổ crop được dời sao cho điểm neo nằm
giữa khung (kẹp trong biên ảnh). Điểm neo lấy theo thứ tự tin cậy giảm dần:

  1. "mat"     — mặt mèo do Haar cascade của OpenCV tìm được (haarcascade_frontalcatface
                 + _extended, chạy 4 cấu hình rồi gộp các hộp trùng nhau; hộp phải nằm
                 TRONG thân mèo nếu có thân → loại hộp "ma" trên nền).
  2. "than"    — thân mèo do YOLOv8n (ONNX, onnxruntime CPU, lớp COCO 15 = cat) tìm được:
                 neo = giữa ngang, 28 % từ mép trên hộp (đầu mèo thường ở phần trên).
  3. "macdinh" — không tìm được gì: (0,5 ; 0,35) — lệch lên trên thay vì giữa ảnh.

Haar chỉ bắt mặt nhìn thẳng và hay nhận nhầm nền; YOLO bắt thân rất ổn. Ghép hai cái: Haar
chỉ được tin khi hộp nằm trong thân (hoặc không có YOLO mà ≥ 2 cấu hình cùng thấy).

Model: YOUTUBE/models/yolov8n.onnx (xuất từ ultralytics yolov8n.pt, imgsz 640, opset 12).
Thiếu file / thiếu onnxruntime → bỏ bước thân, vẫn chạy Haar. Thiếu cv2 → về mặc định.
Kết quả nhớ trong khuon_mat_cache.json (theo đường dẫn + mtime) vì cùng một ảnh được
dùng cho cả bản ngang lẫn bản dọc.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL_YOLO = HERE / "models" / "yolov8n.onnx"
CACHE_FILE = HERE / "khuon_mat_cache.json"

YOLO_IMGSZ = 640
YOLO_LOP_MEO = 15                 # COCO: 15 cat (16 dog)
YOLO_CONF = 0.30
YOLO_NMS = 0.45
HAAR_MAX_DIM = 1000               # thu ảnh về cạnh dài này trước khi dò (nhanh, ổn định)
HAAR_MIN_FACE = 24
# Mặt thật phải đủ to so với thân (≥ 12 % cạnh dài hộp thân) hoặc so với ảnh khi không có
# thân (≥ 8 % cạnh dài ảnh): Haar hay "thấy" mặt 70–90 px trên lông/nền và được 2 cấu hình
# cùng xác nhận, trong khi mặt thật to gấp 3–5 lần (đo trên 6 ảnh Pixabay 09/12/2026).
MAT_TOI_THIEU_THAN = 0.12
MAT_TOI_THIEU_ANH = 0.08
NEO_MAC_DINH = (0.5, 0.35)
NEO_THAN_TY_LE_Y = 0.28           # điểm neo trong hộp thân: 28 % từ mép trên
# Các cấu hình Haar chạy lần lượt: (tên cascade, scaleFactor, minNeighbors, equalizeHist?)
HAAR_CAU_HINH = (
    ("haarcascade_frontalcatface_extended.xml", 1.05, 3, True),
    ("haarcascade_frontalcatface.xml", 1.05, 3, True),
    ("haarcascade_frontalcatface_extended.xml", 1.08, 4, False),
    ("haarcascade_frontalcatface.xml", 1.08, 4, False),
)

_YOLO_SESSION = None
_HAAR = {}


# ── Hình học ────────────────────────────────────────────────────────────────────
def iou(a, b) -> float:
    """IoU của hai hộp (x, y, w, h)."""
    ax0, ay0, aw, ah = a
    bx0, by0, bw, bh = b
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax0 + aw, bx0 + bw), min(ay0 + ah, by0 + bh)
    inter = max(0, ix1 - ix0) * max(0, iy1 - iy0)
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def tam_trong(hop, vung) -> bool:
    """Tâm của hộp nằm trong vùng (đều (x, y, w, h))?"""
    cx, cy = hop[0] + hop[2] / 2, hop[1] + hop[3] / 2
    return vung[0] <= cx <= vung[0] + vung[2] and vung[1] <= cy <= vung[1] + vung[3]


def gop_hop(hops: list[tuple], nguong: float = 0.3) -> list[tuple[tuple, int]]:
    """Gộp các hộp trùng nhau (IoU ≥ nguong) → [(hộp đại diện = hộp lớn nhất cụm, số phiếu)]."""
    cum: list[list[tuple]] = []
    for h in sorted(hops, key=lambda b: -(b[2] * b[3])):
        for c in cum:
            if iou(c[0], h) >= nguong:
                c.append(h)
                break
        else:
            cum.append([h])
    return [(c[0], len(c)) for c in cum]


def centering_cho(neo: tuple[float, float], anh: tuple[int, int], khung: tuple[int, int]) -> tuple[float, float]:
    """Tham số `centering` cho ImageOps.fit để cửa sổ crop cover đặt điểm neo vào GIỮA khung.

    ImageOps.fit: ảnh scale cho PHỦ khung rồi cắt; offset cắt = (kích thước dư) × centering.
    Theo trục bị cắt: muốn tâm cửa sổ = neo → offset = neo·W − crop/2 → centering = offset/(W−crop),
    kẹp 0..1. Trục không bị cắt thì centering vô nghĩa (0,5)."""
    W, H = anh
    bw, bh = khung
    if W <= 0 or H <= 0 or bw <= 0 or bh <= 0:
        return (0.5, 0.5)
    fx, fy = neo
    scale = max(bw / W, bh / H)
    crop_w, crop_h = bw / scale, bh / scale          # cửa sổ cắt trên ảnh gốc
    du_w, du_h = W - crop_w, H - crop_h
    cx = (fx * W - crop_w / 2) / du_w if du_w > 1e-6 else 0.5
    cy = (fy * H - crop_h / 2) / du_h if du_h > 1e-6 else 0.5
    return (min(1.0, max(0.0, cx)), min(1.0, max(0.0, cy)))


# ── YOLO (thân mèo) ─────────────────────────────────────────────────────────────
def _yolo_session():
    global _YOLO_SESSION
    if _YOLO_SESSION is not None:
        return _YOLO_SESSION or None
    if not MODEL_YOLO.is_file():
        _YOLO_SESSION = False
        return None
    try:
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = 2
        so.log_severity_level = 3
        _YOLO_SESSION = ort.InferenceSession(str(MODEL_YOLO), so, providers=["CPUExecutionProvider"])
    except Exception as e:                      # thiếu onnxruntime / file hỏng
        logging.warning(f"⚠️ Không nạp được {MODEL_YOLO.name}: {e}")
        _YOLO_SESSION = False
        return None
    return _YOLO_SESSION


def tim_than_meo(img_bgr) -> tuple[tuple[int, int, int, int], float] | None:
    """Hộp thân mèo to nhất (x, y, w, h) + độ tin cậy, hệ ảnh gốc; None nếu không có/không chạy được."""
    sess = _yolo_session()
    if sess is None:
        return None
    import cv2
    import numpy as np
    H, W = img_bgr.shape[:2]
    s = YOLO_IMGSZ / max(H, W)
    nw, nh = max(1, round(W * s)), max(1, round(H * s))
    resized = cv2.resize(img_bgr, (nw, nh))
    canvas = np.full((YOLO_IMGSZ, YOLO_IMGSZ, 3), 114, dtype=np.uint8)
    px, py = (YOLO_IMGSZ - nw) // 2, (YOLO_IMGSZ - nh) // 2
    canvas[py:py + nh, px:px + nw] = resized
    blob = canvas[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0
    out = sess.run(None, {sess.get_inputs()[0].name: blob})[0]   # (1, 84, 8400)
    pred = out[0].T                                               # (8400, 84)
    scores = pred[:, 4 + YOLO_LOP_MEO]
    keep = scores >= YOLO_CONF
    if not keep.any():
        return None
    boxes_xywh = pred[keep, :4]
    conf = scores[keep]
    xyxy = np.stack([boxes_xywh[:, 0] - boxes_xywh[:, 2] / 2, boxes_xywh[:, 1] - boxes_xywh[:, 3] / 2,
                     boxes_xywh[:, 2], boxes_xywh[:, 3]], axis=1)   # x, y, w, h trên canvas
    idx = cv2.dnn.NMSBoxes(xyxy.tolist(), conf.tolist(), YOLO_CONF, YOLO_NMS)
    if idx is None or len(idx) == 0:
        return None
    best = None
    for i in np.array(idx).flatten():
        x, y, w, h = xyxy[i]
        x0 = max(0, (x - px) / s); y0 = max(0, (y - py) / s)
        x1 = min(W, (x + w - px) / s); y1 = min(H, (y + h - py) / s)
        hop = (int(x0), int(y0), int(x1 - x0), int(y1 - y0))
        diem = hop[2] * hop[3] * float(conf[i])
        if best is None or diem > best[2]:
            best = (hop, float(conf[i]), diem)
    return (best[0], best[1]) if best else None


# ── Haar (mặt mèo) ──────────────────────────────────────────────────────────────
def _haar(ten: str):
    import cv2
    c = _HAAR.get(ten)
    if c is None:
        c = cv2.CascadeClassifier(cv2.data.haarcascades + ten)
        _HAAR[ten] = c
    return None if c.empty() else c


def tim_mat_meo(img_bgr, than: tuple | None = None) -> tuple[tuple[int, int, int, int], int] | None:
    """Mặt mèo đáng tin nhất (x, y, w, h) + số phiếu (số cấu hình cùng thấy), hệ ảnh gốc.

    Có `than` → chỉ nhận hộp có tâm trong thân, diện tích ≤ 60 % thân và cạnh ≥ 12 % cạnh
    dài của thân; 1 phiếu là đủ. Không có `than` → cần ≥ 2 phiếu và cạnh ≥ 8 % cạnh dài ảnh
    (một cấu hình lẻ, hoặc hộp bé, hay là "mặt" trên nền/lông)."""
    import cv2
    H, W = img_bgr.shape[:2]
    s = min(1.0, HAAR_MAX_DIM / max(H, W))
    small = cv2.resize(img_bgr, None, fx=s, fy=s) if s < 1 else img_bgr
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    gray_eq = cv2.equalizeHist(gray)
    hops: list[tuple] = []
    for ten, sf, mn, eq in HAAR_CAU_HINH:
        c = _haar(ten)
        if c is None:
            continue
        faces = c.detectMultiScale(gray_eq if eq else gray, scaleFactor=sf, minNeighbors=mn,
                                   minSize=(HAAR_MIN_FACE, HAAR_MIN_FACE))
        for (x, y, w, h) in faces:
            hops.append((int(x / s), int(y / s), int(w / s), int(h / s)))
    if not hops:
        return None
    ung = []
    for hop, phieu in gop_hop(hops):
        canh = max(hop[2], hop[3])
        if than is not None:
            if not tam_trong(hop, than) or hop[2] * hop[3] > 0.6 * than[2] * than[3]:
                continue
            if canh < MAT_TOI_THIEU_THAN * max(than[2], than[3]):
                continue
        elif phieu < 2 or canh < MAT_TOI_THIEU_ANH * max(W, H):
            continue
        ung.append((hop, phieu))
    if not ung:
        return None
    # Nhiều phiếu nhất; bằng nhau thì hộp lớn hơn (mặt gần máy hơn).
    ung.sort(key=lambda t: (-t[1], -(t[0][2] * t[0][3])))
    return ung[0]


# ── Điểm neo + cache ────────────────────────────────────────────────────────────
def _cache_doc() -> dict:
    try:
        d = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _cache_ghi(cache: dict) -> None:
    try:
        if len(cache) > 2000:                     # giữ gọn: bỏ mục cũ nhất
            for k in sorted(cache, key=lambda k: cache[k].get("luc", 0))[:len(cache) - 1500]:
                cache.pop(k, None)
        CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def phan_tich(path: Path | str, dung_cache: bool = True) -> dict:
    """{"neo": (fx, fy), "nguon": "mat"|"than"|"macdinh", "mat": hộp|None, "than": hộp|None,
    "kich_thuoc": (W, H)}. Không bao giờ ném lỗi: lỗi gì cũng về "macdinh"."""
    path = Path(path)
    key = None
    try:
        st = path.stat()
        key = f"{path.resolve()}|{st.st_mtime_ns}|{st.st_size}"
    except OSError:
        pass
    cache = _cache_doc() if (dung_cache and key) else {}
    if key and key in cache and isinstance(cache[key].get("neo"), list):
        c = cache[key]
        return {"neo": tuple(c["neo"]), "nguon": c.get("nguon", "macdinh"),
                "mat": tuple(c["mat"]) if c.get("mat") else None,
                "than": tuple(c["than"]) if c.get("than") else None,
                "kich_thuoc": tuple(c.get("kich_thuoc") or (0, 0))}
    kq = {"neo": NEO_MAC_DINH, "nguon": "macdinh", "mat": None, "than": None, "kich_thuoc": (0, 0)}
    try:
        import cv2
        import numpy as np
        data = np.fromfile(str(path), dtype=np.uint8)      # imread không đọc được đường dẫn Unicode
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("không giải mã được ảnh")
        H, W = img.shape[:2]
        kq["kich_thuoc"] = (W, H)
        than = tim_than_meo(img)
        if than:
            kq["than"] = than[0]
        mat = tim_mat_meo(img, than[0] if than else None)
        if mat:
            x, y, w, h = mat[0]
            kq["mat"] = mat[0]
            kq["neo"] = ((x + w / 2) / W, (y + h / 2) / H)
            kq["nguon"] = "mat"
        elif than:
            x, y, w, h = than[0]
            kq["neo"] = ((x + w / 2) / W, (y + h * NEO_THAN_TY_LE_Y) / H)
            kq["nguon"] = "than"
    except Exception as e:
        logging.warning(f"⚠️ Không dò được mặt mèo {path.name}: {e}")
        return kq
    if key and dung_cache:
        cache[key] = {"neo": list(kq["neo"]), "nguon": kq["nguon"], "mat": kq["mat"],
                      "than": kq["than"], "kich_thuoc": kq["kich_thuoc"], "luc": time.time()}
        _cache_ghi(cache)
    return kq


def neo_cho_anh(path: Path | str, log=None) -> tuple[float, float]:
    """Điểm neo (fx, fy) của ảnh; ghi một dòng log nguồn neo nếu có log."""
    kq = phan_tich(path)
    if log:
        ten = {"mat": "mặt mèo", "than": "thân mèo (đầu ở phần trên)", "macdinh": "mặc định (lệch lên)"}[kq["nguon"]]
        log(f"🐱 {Path(path).name}: neo theo {ten} ({kq['neo'][0]:.2f}, {kq['neo'][1]:.2f})")
    return kq["neo"]


def centering_cho_anh(path: Path | str, khung: tuple[int, int], log=None) -> tuple[float, float]:
    """Gộp hai bước: điểm neo của ảnh → centering cho ImageOps.fit với khung (w, h)."""
    kq = phan_tich(path)
    W, H = kq["kich_thuoc"]
    if W <= 0 or H <= 0:
        try:
            from PIL import Image
            with Image.open(path) as im:
                W, H = im.size
        except Exception:
            return (0.5, 0.35)
    if log:
        ten = {"mat": "mặt mèo", "than": "thân mèo", "macdinh": "mặc định"}[kq["nguon"]]
        log(f"🐱 {Path(path).name}: cắt quanh {ten} ({kq['neo'][0]:.2f}, {kq['neo'][1]:.2f})")
    return centering_cho(kq["neo"], (W, H), khung)


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="Dò mặt/thân mèo; --ve để vẽ hộp ra thư mục xem thử.")
    ap.add_argument("anh", nargs="+", help="file ảnh hoặc thư mục")
    ap.add_argument("--ve", default="", help="thư mục ghi ảnh có vẽ hộp (đỏ = mặt, xanh = thân, chấm vàng = neo)")
    ap.add_argument("--khong-cache", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    files = []
    for x in a.anh:
        p = Path(x)
        files += sorted(q for q in p.iterdir() if q.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")) if p.is_dir() else [p]
    if a.ve:
        Path(a.ve).mkdir(parents=True, exist_ok=True)
    for f in files:
        t = time.time()
        kq = phan_tich(f, dung_cache=not a.khong_cache)
        print(f"{f.name}: {kq['nguon']} neo=({kq['neo'][0]:.2f},{kq['neo'][1]:.2f}) mat={kq['mat']} than={kq['than']} {time.time()-t:.2f}s")
        if a.ve:
            import cv2
            import numpy as np
            img = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_COLOR)
            if kq["than"]:
                x, y, w, h = kq["than"]; cv2.rectangle(img, (x, y), (x + w, y + h), (255, 160, 0), 4)
            if kq["mat"]:
                x, y, w, h = kq["mat"]; cv2.rectangle(img, (x, y), (x + w, y + h), (0, 0, 255), 4)
            W, H = kq["kich_thuoc"]
            cv2.circle(img, (int(kq["neo"][0] * W), int(kq["neo"][1] * H)), 14, (0, 255, 255), -1)
            cv2.imencode(".jpg", img)[1].tofile(str(Path(a.ve) / f"{f.stem}_neo.jpg"))
    sys.exit(0)
