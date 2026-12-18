# -*- coding: utf-8 -*-
"""🚦 Duyệt truyện từ ĐOẠN 1 (15/12/2026, user: "chia 1 đoạn trước rồi nhận diện đoạn đó rồi gửi
tiêu đề tiếng trung của kịch bản kèm theo nội dung của đoạn 1 lên hỏi AI xem nó có nằm trong 4
nhóm không, có thì mới làm tiếp nhận diện toàn bộ và dịch tiếp, không thì stop chuyển qua làm
kịch bản tiếp theo").

Luồng: run_episode.step_recognize (web) / hai vòng nhiều link của GUI đưa `BoLoc.kiem` vào
nhandien_giongnoi.transcribe_chinese(kiem_doan_dau=…). Nhận diện xong đoạn đầu thì hàm này được
gọi với chữ của đoạn đó → hỏi AI một câu (cách dịch đang chọn: gemini_backend) → True thì nhận
diện nốt phần còn lại, False thì dừng (DungSauDoanDau).

16/12/2026 (user: "phong cách mong muốn của tôi là drama vả mặt lật ngược… muốn biết nguyên nhân
và tóm tắt nhanh nội dung tại sao duyệt và bỏ qua để điều chỉnh dần"): cùng câu hỏi đó AI còn tóm
tắt truyện và chấm điểm 0–10 theo PHONG CÁCH KÊNH (duyet_truyen.json, sửa ở trang /duyettruyen).
Đầu video thường là đoạn tóm tắt cả truyện rồi mới vào chi tiết, nên đoạn 1 đủ để chấm.

Ba kết quả (BoLoc.ket_qua):
  • THUOC  — thuộc một nhóm của danh_sach_phat.NHOM VÀ đủ điểm tối thiểu → làm tiếp. Ngoài nhóm
             mà từ DIEM_NGOAI_NHOM điểm trở lên cũng làm (17/12/2026), không xếp danh sách phát.
  • NGOAI  — ngoài nhóm hoặc thiếu điểm → bỏ tập; ⏩ không chạy lại.
  • LOI    — AI không trả lời được (mất mạng, hết lượt…) → cũng dừng, nhưng KHÔNG ghi gì: ⏩ lần
             sau hỏi lại. Không đoán bừa theo hướng nào.
Hai kết quả đầu đều ghi loc_the_loai.json trong thư mục tập (tóm tắt, điểm, lý do, chữ đoạn 1).
giu_lai() = người dùng bấm "Vẫn làm"; bo_tay() = người dùng bấm "Bỏ". Cả hai hơn ý AI.
"""
from __future__ import annotations

import json
import logging
import re
import sys
import time
from datetime import datetime
from pathlib import Path

_YOUTUBE = Path(__file__).resolve().parent.parent / "YOUTUBE"
if str(_YOUTUBE) not in sys.path:
    sys.path.insert(0, str(_YOUTUBE))

from danh_sach_phat import NHOM, tim_nhom      # noqa: E402

TEN_FILE = "loc_the_loai.json"
THUOC, NGOAI, LOI = "thuoc", "ngoai", "loi"
SO_LAN_HOI = 2
TRA_LOI_TIMEOUT = 180
CHO_CHAT_MOI = 4
CAI_DAT_FILE = Path(__file__).resolve().parent.parent / "duyet_truyen.json"
DIEM_MAC_DINH = 6
DIEM_NGOAI_NHOM = 8             # truyện ngoài nhóm cần ít nhất chừng này điểm mới được làm
PHONG_CACH_MAC_DINH = (
    "Drama vả mặt, lật ngược tình thế.\n"
    "- Nhân vật chính bị ức hiếp, khinh thường, phản bội hoặc đổ oan ngay từ đầu.\n"
    "- Có kẻ xấu rõ ràng, đáng ghét.\n"
    "- Nhân vật chính phản công hoặc lộ thân phận, bằng chứng, thực lực khiến kẻ xấu bẽ mặt.\n"
    "- Kẻ xấu phải trả giá, hối hận hoặc quay lại cầu xin.\n"
    "Không hợp: truyện ngọt ngào êm đềm, hiểu lầm rồi làm hòa, không có kẻ xấu, kể lể buồn mà "
    "không có phản công."
)
# Các câu AI phải trả lời ngoài nhóm + điểm: khoá JSON → nhãn hiện trên trang Duyệt truyện.
CHI_TIET = (("bi_hai", "Ai bị hại"), ("ke_xau", "Kẻ xấu"), ("lat_nguoc", "Lật ngược"),
            ("ket_cuc", "Kết cục"))
NOI_DUNG_TOI_DA = 3000          # ký tự của đoạn 1 gửi đi — thừa để biết thể loại
NOI_DUNG_TOI_THIEU = 60         # ít hơn (nhạc dạo, video không lời đầu) thì không đủ để lọc


# ── Phong cách kênh + điểm tối thiểu ────────────────────────────────────────────
def doc_cai_dat() -> dict:
    """{"phong_cach", "diem_toi_thieu", "ban", "luc", "lich_su"} — thiếu/hỏng file → mặc định.
    Chỉ trang web ghi file này (duyet_truyen.luu_cai_dat); bước nhận diện chỉ đọc."""
    cd = {"phong_cach": PHONG_CACH_MAC_DINH, "diem_toi_thieu": DIEM_MAC_DINH, "ban": 1, "luc": "",
          "lich_su": []}
    try:
        d = json.loads(CAI_DAT_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return cd
    if isinstance(d, dict):
        cd.update({k: d[k] for k in cd if k in d})
    cd["phong_cach"] = str(cd["phong_cach"] or "").strip() or PHONG_CACH_MAC_DINH
    cd["diem_toi_thieu"] = diem_hop_le(cd["diem_toi_thieu"], DIEM_MAC_DINH)
    return cd


def diem_hop_le(v, mac_dinh=None):
    """Điểm 0–10 (số nguyên) hoặc `mac_dinh` khi không đọc được."""
    if isinstance(v, bool):
        return mac_dinh
    try:
        so = round(float(str(v).strip().split("/")[0]))
    except (TypeError, ValueError, OverflowError):
        return mac_dinh
    return so if 0 <= so <= 10 else mac_dinh


def quyet_dinh(kq: dict, diem_toi_thieu: int) -> str:
    """Lý do máy loại: "" = duyệt · "nhom" = ngoài nhóm và không đủ điểm cao · "diem" = thiếu điểm phong cách."""
    if (kq.get("diem") or 0) >= diem_can(kq, diem_toi_thieu):
        return ""
    return "diem" if kq.get("nhom") else "nhom"


def diem_can(kq: dict, diem_toi_thieu: int) -> int:
    """Điểm truyện này phải đạt: trong nhóm = mức tối thiểu; ngoài nhóm = ít nhất DIEM_NGOAI_NHOM."""
    return diem_toi_thieu if kq.get("nhom") else max(DIEM_NGOAI_NHOM, diem_toi_thieu)


# ── Đề bài + đọc câu trả lời ────────────────────────────────────────────────────
def de_bai(tieu_de: str, noi_dung: str, phong_cach: str = "") -> str:
    phong_cach = (phong_cach or "").strip() or doc_cai_dat()["phong_cach"]
    so = len(NHOM)                      # nhóm cuối (Tâm Lý Xã Hội) là nhóm rộng nhất → xét sau cùng
    nhom = "\n".join(f"{i}. {n['ten']}: {n['mo_ta']}." for i, n in enumerate(NHOM, 1))
    return (
        f"Bạn duyệt truyện audio tiếng Trung cho một kênh truyện tiếng Việt. Kênh CHỈ làm {so} nhóm sau:\n"
        f"{nhom}\n\n"
        f"PHONG CÁCH KÊNH MUỐN:\n{phong_cach}\n\n"
        "Đọc tiêu đề và đoạn mở đầu bên dưới. Đầu video thường là phần TÓM TẮT cả truyện (tình "
        "huống chính, cú lật ngược), tới một câu chào / xin like của kênh gốc (ví dụ 邀你一起看书, "
        "点点赞) rồi mới kể chi tiết từ đầu. Hãy dựa trước hết vào phần tóm tắt đó.\n\n"
        "VIỆC 1 — xếp nhóm:\n"
        "- Có dấu hiệu rõ của một nhóm thì chọn nhóm đó, kể cả khi truyện pha thêm thể loại khác "
        "(ví dụ trả thù, mạt thế có trùng sinh vẫn là nhóm 2).\n"
        f"- Hợp nhiều nhóm thì chọn nhóm nổi bật nhất; nhóm {so} chỉ chọn khi không hợp nhóm 1–{so - 1}.\n"
        "- Không có dấu hiệu của nhóm nào (ví dụ linh dị, trinh thám, tu tiên, mạt thế, khoa học "
        "viễn tưởng thuần, kể cả khi xảy ra ở trường học hay trong gia đình) thì trả 0.\n"
        "- Truyện chỉ xoay quanh chuyện yêu đương thời hiện đại (tổng tài, cưới trước yêu sau, truy "
        "thê, thanh mai trúc mã) hoặc chỉ là chuyện học đường êm đềm thì trả 0. Nhưng truyện trường "
        f"học, công sở có người bị chèn ép rồi trả đũa / vả mặt kẻ xấu thì vẫn là nhóm {so}.\n"
        "- Tiêu đề thường chỉ ghi chung chung (复仇, 爽文, 已完结…); khi đó hãy dựa vào nội dung.\n"
        "\nVIỆC 2 — chấm điểm 0–10 xem truyện hợp PHONG CÁCH KÊNH MUỐN tới đâu (chấm cả khi nhóm là 0):\n"
        "- 9–10: có đủ mọi yếu tố chính, rất mạnh. 6–8: có các yếu tố chính, thấy rõ trong nội dung. "
        "3–5: chỉ có một phần. 0–2: gần như không có hoặc trái hẳn.\n"
        "- Chỉ chấm theo tình tiết CÓ THẬT trong đoạn dưới đây, không đoán phần chưa thấy. Chấm "
        "thẳng tay, không nể.\n\n"
        "Nội dung là lời đọc nhận diện tự động, có thể sai vài chữ. Viết tiếng Việt đời thường, dễ "
        "hiểu. KHÔNG dịch nguyên văn, KHÔNG viết tiếp truyện.\n\n"
        "Trả về DUY NHẤT một dòng JSON, không thêm chữ nào khác:\n"
        '{"nhom": <' + "|".join(str(i) for i in range(so + 1)) + '>, "diem": <0–10>, '
        '"co_tom_tat_dau": <true nếu đầu đoạn có phần tóm tắt truyện, không thì false>, '
        '"tom_tat": "<2–3 câu: ai, gặp chuyện gì, lật ngược ra sao>", '
        '"bi_hai": "<ai bị hại, bị thế nào>", "ke_xau": "<ai, đã làm gì>", '
        '"lat_nguoc": "<lật ngược bằng cách nào>", "ket_cuc": "<kẻ xấu ra sao>", '
        '"ly_do": "<một câu: vì sao cho điểm và nhóm đó, nêu tình tiết cụ thể>"}\n'
        'Mục nào đoạn dưới chưa cho biết thì ghi "chưa thấy".\n\n'
        f"TIÊU ĐỀ: {(tieu_de or '').strip() or '(không có)'}\n"
        f"ĐOẠN MỞ ĐẦU:\n{(noi_dung or '').strip()[:NOI_DUNG_TOI_DA]}"
    )


def doc_tra_loi(ans: str) -> dict | None:
    """Câu trả lời của AI → {"nhom", "diem", "tom_tat", "ly_do", "co_tom_tat_dau", …CHI_TIET};
    None = không đọc được hoặc thiếu điểm (hỏi lại)."""
    for m in re.finditer(r"\{[^{}]*\}", ans or "", re.S):
        try:
            d = json.loads(m.group(0), strict=False)
        except ValueError:
            continue
        if not isinstance(d, dict) or "nhom" not in d:
            continue
        v = d["nhom"]
        if isinstance(v, bool) or v is None:
            continue
        s = str(v).strip()
        if re.fullmatch(r"\d+(\.0)?", s):
            so = int(float(s))
            if so > len(NHOM):
                continue
            ten = NHOM[so - 1]["ten"] if so else ""
        else:
            ten = tim_nhom(s)           # AI ghi tên nhóm thay vì số
            if not ten:
                continue
        diem = diem_hop_le(d.get("diem"))
        if diem is None:
            continue
        kq = {k: " ".join(str(d.get(k) or "").split())
              for k in ("tom_tat", "ly_do", *(k for k, _ in CHI_TIET))}
        return dict(kq, nhom=ten, diem=diem, co_tom_tat_dau=d.get("co_tom_tat_dau") is not False)
    return None


def hoi_ai(tieu_de: str, noi_dung: str, state: dict, log=None, so_lan: int = SO_LAN_HOI,
           phong_cach: str = "") -> dict | None:
    """Gửi câu hỏi, trả kết quả doc_tra_loi hoặc None. state["driver"]: phiên AI dùng chung với
    bước dịch / SEO của cùng lượt chạy (chưa có thì mở và để lại đó cho bước sau)."""
    log = log or logging.info
    return hoi(de_bai(tieu_de, noi_dung, phong_cach), doc_tra_loi, state, log, so_lan)


def hoi(cau: str, doc_kq, state: dict, log, so_lan: int = SO_LAN_HOI):
    """Gửi `cau` sang AI đang chọn, đọc bằng `doc_kq`; đọc không ra thì hỏi lại. None = thua."""
    import dich_gemini as g
    for lan in range(1, max(1, so_lan) + 1):
        try:
            if state.get("driver") is None:
                state["driver"] = g.init_firefox(on_log=log)
            else:
                state["driver"].get(g.GEMINI_URL)      # chat mới, không lẫn truyện trước
                if not g._is_cli(state["driver"]):
                    time.sleep(CHO_CHAT_MOI)
            log(f"🚦 Hỏi {g.browser_label()}"
                + (f" — lần {lan}" if lan > 1 else "") + "...")
            ans = g.send_to_gemini(state["driver"], cau, on_log=log, timeout=TRA_LOI_TIMEOUT)
        except Exception as e:
            log(f"⚠️ Hỏi AI lỗi: {e}")
            continue
        kq = doc_kq(ans or "")
        if kq:
            return kq
        log(f"⚠️ AI không trả đúng mẫu JSON: {' '.join((ans or '').split())[:160]}")
    return None


# ── Sổ trong thư mục tập ────────────────────────────────────────────────────────
def doc(folder) -> dict:
    try:
        d = json.loads((Path(folder) / TEN_FILE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and isinstance(d.get("thuoc"), bool) else {}
    except (OSError, ValueError):
        return {}


def ghi(folder, **kq) -> None:
    kq["luc"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        (Path(folder) / TEN_FILE).write_text(json.dumps(kq, ensure_ascii=False, indent=1),
                                             encoding="utf-8")
    except OSError as e:
        logging.warning(f"🚦 Không ghi được {TEN_FILE}: {e}")


def ly_do_bi_loai(folder) -> str:
    """Tập đã bị bỏ (AI loại hoặc người dùng bấm Bỏ) → câu lý do; "" = chưa hỏi / được làm."""
    d = doc(folder)
    if not d or d["thuoc"]:
        return ""
    return cau_ly_do(d)


def cau_ly_do(d: dict) -> str:
    if d.get("tay"):
        return "bạn chọn bỏ"
    dau = [] if d.get("loai") == "diem" else [f"ngoài {len(NHOM)} nhóm truyện"]
    if d.get("diem_can") is not None:
        dau.append(f"hợp phong cách {d.get('diem')}/10, cần {d['diem_can']}")
    dau = ", ".join(dau)
    return dau + (f" — {d['ly_do']}" if d.get("ly_do") else "")


def bo_tay_tap(folder) -> bool:
    """Người dùng đã bấm Bỏ tập này (bỏ cả khi ô lọc đang tắt hoặc tập đã nhận diện)."""
    d = doc(folder)
    return bool(d) and not d["thuoc"] and bool(d.get("tay"))


def giu_tay_tap(folder) -> bool:
    """Người dùng đã bấm Vẫn làm tập này."""
    d = doc(folder)
    return bool(d) and d["thuoc"] and bool(d.get("tay"))


def _dat_tay(folder, lam: bool) -> None:
    d = doc(folder)
    d.pop("luc", None)
    ghi(folder, **dict(d, thuoc=lam, tay=True))


def giu_lai(folder) -> None:
    """Người dùng bấm "Vẫn làm": lần chạy sau không hỏi AI nữa."""
    _dat_tay(folder, True)


def bo_tay(folder) -> None:
    """Người dùng bấm "Bỏ": ⏩ bỏ qua tập này."""
    _dat_tay(folder, False)


def tieu_de_trung(folder, source: str = "") -> str:
    """Tiêu đề gốc: phần sau " - " của tên thư mục tập (source_label đã lấy lúc tạo thư mục);
    không có thì tên file nguồn."""
    ten = Path(folder).name
    if " - " in ten:
        return ten.split(" - ", 1)[1].strip()
    s = (source or "").strip().strip('"').strip("'")
    return "" if s.lower().startswith(("http://", "https://")) else Path(s).stem


class BoLoc:
    """Một lượt lọc cho một tập; `kiem` là hàm đưa vào transcribe_chinese(kiem_doan_dau=…)."""

    def __init__(self, folder, source: str = "", state: dict | None = None, log=None):
        self.folder, self.source = Path(folder), source
        self.state = state if state is not None else {}
        self.log = log or logging.info
        self.ket_qua, self.ly_do = THUOC, ""

    def kiem(self, noi_dung: str) -> bool:
        chu = re.sub(r"\s+", "", noi_dung or "")
        if len(chu) < NOI_DUNG_TOI_THIEU:
            self.log(f"🚦 Đoạn 1 chỉ có {len(chu)} chữ — không đủ để lọc thể loại, làm tiếp.")
            return True
        tieu_de = tieu_de_trung(self.folder, self.source)
        kq = hoi_ai(tieu_de, noi_dung, self.state, self.log)
        if kq is None:
            self.ket_qua, self.ly_do = LOI, "AI không trả lời được câu hỏi duyệt truyện"
            return False
        cd = doc_cai_dat()
        loai = quyet_dinh(kq, cd["diem_toi_thieu"])
        d = dict(kq, tieu_de=tieu_de, thuoc=not loai, ai_duyet=not loai, loai=loai,
                 diem_can=diem_can(kq, cd["diem_toi_thieu"]), ban=cd["ban"],
                 doan_1=(noi_dung or "").strip()[:NOI_DUNG_TOI_DA])
        ghi(self.folder, **d)
        self.log(f"📝 Tóm tắt: {kq['tom_tat']}")
        if not loai:
            self.ly_do = kq["ly_do"]
            nhom = f"nhóm “{kq['nhom']}”" if kq["nhom"] else f"ngoài {len(NHOM)} nhóm nhưng rất hợp phong cách"
            self.log(f"✅ DUYỆT {kq['diem']}/10, {nhom} — {kq['ly_do']} → nhận diện tiếp toàn bộ.")
            return True
        self.ket_qua, self.ly_do = NGOAI, cau_ly_do(d)
        return False


def tao(folder, source: str = "", state: dict | None = None, log=None) -> BoLoc | None:
    """BoLoc cho tập, hoặc None khi không cần hỏi nữa (đã hỏi và thuộc nhóm / người dùng đã
    bấm "vẫn làm"). Tập đang bị loại thì bên gọi tự bỏ qua bằng ly_do_bi_loai trước."""
    if doc(folder).get("thuoc") is True:
        return None
    return BoLoc(folder, source, state, log)
