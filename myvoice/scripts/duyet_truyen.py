# -*- coding: utf-8 -*-
"""🚦 Duyệt truyện (16/12/2026, user: "muốn biết nguyên nhân và tóm tắt nhanh nội dung tại sao
duyệt và bỏ qua để điều chỉnh dần dần… trong web app, không cần chat với Claude nữa").

Lõi cho trang web /duyettruyen. Việc DUYỆT thật nằm ở loc_the_loai.BoLoc (bước nhận diện, sau đoạn
1), kết quả ở loc_the_loai.json của từng tập. File này lo phần chỉnh dần:
  • cài đặt  duyet_truyen.json            phong cách kênh + điểm tối thiểu + các bản cũ
  • đánh giá duyet_truyen_danhgia.json    👍/👎 + ghi chú, kèm bản chụp tóm tắt (xoá thư mục tập
                                          vẫn còn để AI học)
  • chấm thử duyet_truyen_thu.json        kết quả chấm lại theo một phong cách CHƯA áp dụng
  • AI gợi ý: đọc đánh giá + lời người dùng → viết lại phong cách; chỉ điền vào ô, người dùng bấm
    Lưu mới có hiệu lực.
Chấm thử và gợi ý không đổi kết quả duyệt của tập nào. Đổi phong cách chỉ áp cho truyện hỏi AI
SAU đó; tập đã bỏ muốn làm thì bấm "Vẫn làm".
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime
from pathlib import Path

import loc_the_loai as loc

GOC = Path(__file__).resolve().parent.parent
DANH_GIA_FILE = GOC / "duyet_truyen_danhgia.json"
THU_FILE = GOC / "duyet_truyen_thu.json"
PHONG_CACH_TOI_DA = 2000        # ký tự
GHI_CHU_TOI_DA = 300
SO_BAN_CU = 20
SO_DANH_GIA_GUI = 30            # số 👍/👎 mới nhất gửi cho AI khi xin gợi ý
SO_CHAM_THU = (1, 50)
MAX_LINES = 200
_khoa_file = threading.RLock()


class DuyetError(RuntimeError):
    pass


# ── File ─────────────────────────────────────────────────────────────────────
def _doc(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _ghi(p: Path, d: dict) -> None:
    tam = p.with_suffix(".tam")
    tam.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tam, p)              # bước nhận diện có thể đang đọc file này


def _luc() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _kiem_cai_dat(phong_cach, diem) -> tuple[str, int]:
    pc = "\n".join(d.rstrip() for d in str(phong_cach or "").replace("\r\n", "\n").split("\n")).strip()
    if not pc:
        raise DuyetError("Ô phong cách đang trống.")
    if len(pc) > PHONG_CACH_TOI_DA:
        raise DuyetError(f"Phong cách dài {len(pc)} ký tự — tối đa {PHONG_CACH_TOI_DA}.")
    so = loc.diem_hop_le(diem)
    if so is None:
        raise DuyetError("Điểm tối thiểu phải từ 0 đến 10.")
    return pc, so


def luu_cai_dat(phong_cach, diem) -> dict:
    """Áp dụng phong cách mới; bản đang dùng chuyển vào lich_su. Không đổi gì thì thôi."""
    pc, so = _kiem_cai_dat(phong_cach, diem)
    with _khoa_file:
        cu = loc.doc_cai_dat()
        if (pc, so) == (cu["phong_cach"], cu["diem_toi_thieu"]):
            return cu
        ban_cu = {k: cu[k] for k in ("ban", "luc", "phong_cach", "diem_toi_thieu")}
        moi = {"phong_cach": pc, "diem_toi_thieu": so, "ban": int(cu["ban"]) + 1, "luc": _luc(),
               "lich_su": [ban_cu, *cu["lich_su"]][:SO_BAN_CU]}
        _ghi(loc.CAI_DAT_FILE, moi)
        return moi


# ── Câu hỏi xin gợi ý ────────────────────────────────────────────────────────
def de_bai_goi_y(cai_dat: dict, danh_gia: list[dict], y_muon: str = "") -> str:
    dong = []
    for d in danh_gia[:SO_DANH_GIA_GUI]:
        dong.append(
            f"- Máy {'DUYỆT' if d.get('duyet') else 'BỎ'} ({d.get('diem')}/10). Chủ kênh: "
            + ("ĐÚNG Ý" if d.get("y") == "dung" else "SAI Ý")
            + (f", ghi chú: “{d['ghi_chu']}”" if d.get("ghi_chu") else "")
            + f". Truyện: {d.get('tom_tat')} Lý do của máy: {d.get('ly_do')}")
    return (
        "Bạn giúp chủ một kênh truyện audio chỉnh BẢN MÔ TẢ PHONG CÁCH dùng để AI chấm điểm 0–10 "
        "và lọc truyện. Truyện dưới điểm tối thiểu bị bỏ.\n\n"
        f"BẢN ĐANG DÙNG (điểm tối thiểu {cai_dat['diem_toi_thieu']}):\n{cai_dat['phong_cach']}\n\n"
        f"CHỦ KÊNH MUỐN: {y_muon.strip() or '(không nói thêm)'}\n\n"
        "ĐÁNH GIÁ CỦA CHỦ KÊNH VỀ CÁC LẦN MÁY CHẤM:\n" + ("\n".join(dong) or "(chưa có)") + "\n\n"
        "Hãy viết lại bản mô tả sao cho máy chấm khớp ý chủ kênh hơn:\n"
        "- Ưu tiên lời CHỦ KÊNH MUỐN, rồi tới các lần SAI Ý; giữ nguyên những điều đang ĐÚNG Ý.\n"
        "- Viết tiếng Việt đơn giản, gạch đầu dòng ngắn, nêu tình tiết nhìn thấy được trong truyện; "
        "có phần “Hợp” và “Không hợp”. Dưới 1200 ký tự.\n"
        "- Rút quy tắc chung, KHÔNG nêu tên truyện hay tên nhân vật cụ thể.\n"
        "- Chỉ đổi điểm tối thiểu khi các đánh giá cho thấy rõ là cần.\n"
        "- Chưa đủ căn cứ để sửa thì trả lại bản đang dùng và nói rõ.\n\n"
        "Trả về DUY NHẤT một JSON, không thêm chữ nào khác (xuống dòng trong chuỗi ghi là \\n, không "
        "dùng dấu ngoặc nhọn hay dấu nháy kép trong chuỗi):\n"
        '{"phong_cach": "<bản mô tả mới>", "diem_toi_thieu": <0–10>, '
        '"giai_thich": "<2–3 câu: đã đổi gì, vì sao>"}')


def doc_goi_y(ans: str) -> dict | None:
    for m in re.finditer(r"\{[^{}]*\}", ans or "", re.S):
        try:
            d = json.loads(m.group(0), strict=False)
            pc, so = _kiem_cai_dat(d.get("phong_cach"), d.get("diem_toi_thieu"))
        except (ValueError, AttributeError, DuyetError):
            continue
        return {"phong_cach": pc, "diem_toi_thieu": so,
                "giai_thich": " ".join(str(d.get("giai_thich") or "").split())}
    return None


# ── Trang web ────────────────────────────────────────────────────────────────
class QuanLy:
    """Trạng thái trang + việc hỏi AI ở luồng nền, mỗi lúc một việc.

    ds_tap() → [{"tap", "folder", "nguon", "da_nghe", "doan_1"(folder) → chữ đoạn 1}] (core.ds_tap_duyet).
    ai_ban() → câu lý do khi phiên AI đang bận việc khác ("" = dùng được)."""

    def __init__(self, ds_tap, ai_ban=lambda: ""):
        self._ds_tap, self._ai_ban = ds_tap, ai_ban
        self._lock = threading.RLock()
        self._dung = threading.Event()
        self._thread = None
        self.lines, self.dang, self.loi = [], "", ""     # dang: "" | "cham" | "goi_y"
        self.xong = self.tong = 0
        self.goi_y_moi = None

    def log(self, msg, *_a, **_k):
        with self._lock:
            self.lines.append(f"{time.strftime('%H:%M:%S')} {msg}")
            del self.lines[:-MAX_LINES]

    # ── bảng ──
    def _hang(self, t: dict, thu: dict, danh_gia: dict) -> dict | None:
        d, kt = loc.doc(t["folder"]), (thu.get("kq") or {}).get(t["tap"])
        if not d and not kt:
            return None
        goc = d if d.get("tom_tat") or not kt else kt
        h = {"tap": t["tap"], "ten": t["folder"].name.split(" - ", 1)[-1], "da_nghe": t["da_nghe"],
             "nguon": t["nguon"] if str(t["nguon"]).startswith(("http://", "https://")) else "",
             "co_duyet": bool(d), "lam": d.get("thuoc"), "tay": bool(d.get("tay")),
             "ai_duyet": d.get("ai_duyet", None if d.get("tay") else d.get("thuoc")),
             "vi_sao_bo": "" if not d or d.get("thuoc") else loc.cau_ly_do(d),
             "luc": d.get("luc") or (kt or {}).get("luc", ""), "ban": d.get("ban"),
             "diem_can": d.get("diem_can")}
        h.update({k: goc.get(k) for k in ("nhom", "diem", "tom_tat", "ly_do", "co_tom_tat_dau")})
        h["chi_tiet"] = [[nhan, goc[k]] for k, nhan in loc.CHI_TIET if goc.get(k)]
        if kt:
            loai = loc.quyet_dinh(kt, thu["diem_toi_thieu"])
            h["thu"] = {"diem": kt["diem"], "nhom": kt["nhom"], "duyet": not loai, "ly_do": kt["ly_do"],
                        "doi": h["ai_duyet"] is not None and h["ai_duyet"] == bool(loai)}
        g = danh_gia.get(t["tap"]) or {}
        h["y"], h["ghi_chu"] = g.get("y", ""), g.get("ghi_chu", "")
        return h

    def state(self) -> dict:
        thu, dg = _doc(THU_FILE), _doc(DANH_GIA_FILE)
        tap = self._ds_tap()
        ds = [h for h in (self._hang(t, thu, dg) for t in tap) if h]
        ds.sort(key=lambda h: int(h["tap"]), reverse=True)
        with self._lock:
            return {"cai_dat": loc.doc_cai_dat(), "ds": ds, "dang": self.dang, "loi": self.loi,
                    "xong": self.xong, "tong": self.tong, "lines": list(self.lines),
                    "goi_y": self.goi_y_moi, "so_danh_gia": sum(1 for g in dg.values() if g.get("y")),
                    "thu": {k: thu.get(k) for k in ("phong_cach", "diem_toi_thieu", "luc")} if thu else None}

    def _tim(self, tap: str) -> dict:
        t = next((t for t in self._ds_tap() if t["tap"] == str(tap).strip().zfill(2)), None)
        if not t:
            raise DuyetError(f"Không thấy thư mục của tập {tap}.")
        return t

    # ── lệnh từ giao diện ──
    def danh_gia(self, tap, y, ghi_chu="") -> None:
        """y: "dung" | "sai" | "" (bỏ đánh giá). Chụp lại kết quả máy để AI học về sau."""
        if y not in ("dung", "sai", ""):
            raise DuyetError("Đánh giá không hợp lệ.")
        t = self._tim(tap)
        with _khoa_file:
            dg = _doc(DANH_GIA_FILE)
            h = self._hang(t, _doc(THU_FILE), {})
            if not h:
                raise DuyetError(f"Tập {tap} chưa được chấm.")
            ghi_chu = " ".join(str(ghi_chu or "").split())[:GHI_CHU_TOI_DA]
            if not y and not ghi_chu:
                dg.pop(t["tap"], None)
            else:
                duyet = h["ai_duyet"] if h["ai_duyet"] is not None else (h.get("thu") or {}).get("duyet", h["lam"])
                dg[t["tap"]] = {"y": y, "ghi_chu": ghi_chu, "duyet": bool(duyet), "luc": _luc(),
                                **{k: h[k] for k in ("ten", "nhom", "diem", "tom_tat", "ly_do")}}
            _ghi(DANH_GIA_FILE, dg)

    def chon(self, tap, lam: bool) -> None:
        t = self._tim(tap)
        (loc.giu_lai if lam else loc.bo_tay)(t["folder"])

    def luu(self, phong_cach, diem) -> None:
        luu_cai_dat(phong_cach, diem)
        self.goi_y_moi = None

    def dung(self) -> None:
        self._dung.set()

    def cham_thu(self, phong_cach, diem, so) -> None:
        pc, muc = _kiem_cai_dat(phong_cach, diem)
        try:
            so = max(SO_CHAM_THU[0], min(SO_CHAM_THU[1], int(so)))
        except (TypeError, ValueError):
            so = 10
        self._bat_dau("cham", self._cham, pc, muc, so)

    def goi_y(self, y_muon="") -> None:
        y_muon = " ".join(str(y_muon or "").split())[:1000]
        dg = sorted((g for g in _doc(DANH_GIA_FILE).values() if g.get("y")),
                    key=lambda g: g.get("luc", ""), reverse=True)
        if not dg and not y_muon:
            raise DuyetError("Bấm 👍/👎 vài truyện, hoặc ghi điều muốn chỉnh, rồi xin gợi ý.")
        self._bat_dau("goi_y", self._goi_y, dg, y_muon)

    # ── việc nền ──
    def _bat_dau(self, viec, ham, *args):
        with self._lock:
            if self.dang:
                raise DuyetError("AI đang làm dở việc trước — đợi xong đã.")
            ban = self._ai_ban()
            if ban:
                raise DuyetError(ban)
            self.dang, self.loi, self.xong, self.tong = viec, "", 0, 0
            self._dung.clear()

            def chay():
                state = {}
                try:
                    ham(state, *args)
                except Exception as e:
                    with self._lock:
                        self.loi = str(e) or type(e).__name__
                    self.log(f"❌ {e}")
                finally:
                    try:
                        if state.get("driver") is not None:
                            state["driver"].quit()
                    except Exception:
                        pass
                    with self._lock:
                        self.dang = ""
            self._thread = threading.Thread(target=chay, daemon=True, name="duyet-truyen")
            self._thread.start()

    def _cham(self, state, pc, muc, so):
        tap = sorted(self._ds_tap(), key=lambda t: int(t["tap"]), reverse=True)
        chon = []
        for t in tap:
            chu = loc.doc(t["folder"]).get("doan_1") or t["doan_1"](t["folder"])
            if chu:
                chon.append((t, chu))
            if len(chon) >= so:
                break
        if not chon:
            raise DuyetError("Chưa có truyện nào đã nhận diện để chấm thử.")
        self.tong = len(chon)
        self.log(f"🧪 Chấm thử {len(chon)} truyện mới nhất, mức tối thiểu {muc}.")
        thu = {"phong_cach": pc, "diem_toi_thieu": muc, "luc": _luc(), "kq": {}}
        hong = 0
        for t, chu in chon:
            if self._dung.is_set():
                self.log("⏹ Đã dừng.")
                break
            kq = loc.hoi_ai(loc.tieu_de_trung(t["folder"], t["nguon"]), chu, state, self.log, phong_cach=pc)
            if kq:
                hong = 0
                thu["kq"][t["tap"]] = dict(kq, luc=_luc())
                _ghi(THU_FILE, thu)
                loai = loc.quyet_dinh(kq, muc)
                self.log(f"{'🚫 bỏ' if loai else '✅ duyệt'} · tập {t['tap']} · {kq['diem']}/10 — {kq['ly_do']}")
            else:
                hong += 1
                self.log(f"⚠️ Tập {t['tap']}: AI không chấm được.")
                if hong >= 2:
                    raise DuyetError("AI không trả lời 2 truyện liền — dừng chấm thử.")
            self.xong += 1

    def _goi_y(self, state, dg, y_muon):
        self.log(f"💡 Xin AI gợi ý từ {min(len(dg), SO_DANH_GIA_GUI)} đánh giá.")
        kq = loc.hoi(de_bai_goi_y(loc.doc_cai_dat(), dg, y_muon), doc_goi_y, state, self.log)
        if not kq:
            raise DuyetError("AI chưa đưa ra được gợi ý — thử lại sau.")
        self.goi_y_moi = kq
        self.log(f"💡 {kq['giai_thich']}")
