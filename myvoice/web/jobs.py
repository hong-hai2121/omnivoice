"""Hàng đợi công việc cho bản web — MỘT worker duy nhất.

Vì sao chỉ một: mọi bước nặng đều tranh nhau tài nguyên độc quyền — GPU (Whisper,
OmniVoice), profile Firefox (Gemini/SEO chỉ mở được một phiên), ffmpeg ăn hết CPU.
Chạy song song không nhanh hơn mà chỉ gây tranh chấp, nên các việc xếp hàng và
chạy lần lượt, đúng như GUI vẫn làm.

Mỗi bước là một tiến trình con (runner trong web/runners hoặc script CLI có sẵn).
Nhờ vậy server nhẹ, bước treo thì kill được, và bước nào crash cũng không kéo sập
bảng điều khiển.
"""

from __future__ import annotations

import contextvars
import itertools
import re
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

CREATE_NO_WINDOW = 0x08000000

# ── Nhật ký: in thẳng ra cửa sổ console của server ──────────────────────────
# Chỗ xem tiến trình ĐẦY ĐỦ là cửa sổ console đã mở sẵn khi bật server
# (chay_web.bat / nút 🌐 Bảng web của GUI). Riêng hàng đợi ĐĂNG còn giữ thêm một
# vòng đệm (LogTail bên dưới) để trang web và GUI cùng nhìn thấy — xem chú thích ở đó.
_print_lock = threading.Lock()

try:        # console Windows thường là cp1252 → emoji/tiếng Việt sẽ nổ khi in
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # type: ignore[union-attr]
except Exception:
    pass

# ── Nhật ký RA TỆP (05/11/2026) ─────────────────────────────────────────────
# Console chỉ nằm trong RAM: đêm 05/11/2026 mẻ 6 tập hỏng vì driver card màn hình treo,
# ô ⏻ tắt máy, sáng ra không còn dòng nào để biết lý do. Từ đó mọi dòng log() còn được
# chép ra <thư mục>/hangdoi_YYYY-MM-DD.log (mỗi ngày một tệp, mỗi dòng kèm giờ), xả ra
# đĩa theo TỪNG DÒNG để `shutdown /s /f` không nuốt mất phần cuối — phần cần đọc nhất.
#
# MẶC ĐỊNH TẮT: chỉ server THẬT bật (main() của web/server.py gọi bat_nhat_ky_tep) —
# import module này trong test hay script lẻ thì không sinh tệp nào. myvideo dùng chung
# JobRunner nên server của nó bật riêng với thư mục của nó, hai app không ghi lẫn nhau.
NHATKY_GIU_NGAY = 14            # tệp cũ hơn ngần này ngày thì xoá lúc mở tệp của ngày mới
_TEP_NHATKY = re.compile(r"hangdoi_(\d{4}-\d{2}-\d{2})\.log")
_tep: dict = {"dir": None, "ngay": "", "f": None, "nghi_toi": 0.0}
# Đầu dòng của các MỐC CHÍNH (việc bắt đầu/xong/lỗi, bước, tắt máy…) — trang 📜 Nhật ký
# mặc định chỉ hiện các dòng này; hàng nghìn dòng "[12/703] 'câu…'" thì ẩn.
_MOC_NHATKY = ("▶", "➕", "✅", "❌", "⛔", "⚠", "⏹", "⏭", "⏸", "⏻", "🌙", "☀", "✖", "🌐",
               "──", "📂", "🎧", "📢", "Lỗi")


def bat_nhat_ky_tep(thu_muc) -> None:
    """Bật chép nhật ký ra tệp trong `thu_muc` (None = tắt). Gọi lúc server khởi động."""
    with _print_lock:
        _dong_tep()
        _tep.update(dir=Path(thu_muc) if thu_muc else None, nghi_toi=0.0)


def thu_muc_nhat_ky() -> Path | None:
    """Thư mục đang chép nhật ký ra (None = chưa bật)."""
    return _tep["dir"]


def _dong_tep() -> None:
    f = _tep["f"]
    _tep.update(f=None, ngay="")
    if f is not None:
        try:
            f.close()
        except Exception:
            pass


def _don_tep_cu(thu_muc: Path, hom_nay: datetime) -> None:
    """Xoá tệp nhật ký cũ hơn NHATKY_GIU_NGAY ngày (tính theo ngày trong TÊN tệp)."""
    moc = (hom_nay - timedelta(days=NHATKY_GIU_NGAY)).strftime("%Y-%m-%d")
    for p in thu_muc.glob("hangdoi_*.log"):
        m = _TEP_NHATKY.fullmatch(p.name)
        if m and m.group(1) < moc:
            try:
                p.unlink()
            except OSError:
                pass


def _ghi_tep(line: str) -> None:
    """Chép một dòng vào tệp của hôm nay — gọi TRONG _print_lock.

    Hỏng (đĩa đầy, thư mục bị khoá…) thì bỏ qua: nhật ký không được làm hỏng việc đang
    chạy. Nghỉ 60 giây rồi mới thử mở lại, khỏi vấp cùng một lỗi ở từng dòng."""
    thu_muc = _tep["dir"]
    if thu_muc is None:
        return
    now = datetime.now()
    ngay = now.strftime("%Y-%m-%d")
    try:
        if _tep["f"] is None or _tep["ngay"] != ngay:
            if time.monotonic() < _tep["nghi_toi"]:
                return
            _dong_tep()
            thu_muc.mkdir(parents=True, exist_ok=True)
            # buffering=1 = xả theo dòng: tắt máy đột ngột vẫn còn tới dòng cuối cùng.
            _tep["f"] = open(thu_muc / f"hangdoi_{ngay}.log", "a", encoding="utf-8",
                             buffering=1)
            _tep["ngay"] = ngay
            _don_tep_cu(thu_muc, now)
        _tep["f"].write(f"{now:%H:%M:%S}  {line}\n")
    except Exception:
        _dong_tep()
        _tep["nghi_toi"] = time.monotonic() + 60


def cac_ngay_nhat_ky() -> list[str]:
    """Các ngày đang có tệp nhật ký (YYYY-MM-DD), mới nhất trước."""
    thu_muc = _tep["dir"]
    if thu_muc is None or not thu_muc.is_dir():
        return []
    ngay = [m.group(1) for p in thu_muc.glob("hangdoi_*.log")
            if (m := _TEP_NHATKY.fullmatch(p.name))]
    return sorted(ngay, reverse=True)


def doc_nhat_ky(ngay: str = "", chi_moc: bool = False,
                toi_da: int = 3000) -> tuple[str, list[str], int]:
    """Đọc tệp nhật ký của `ngay` (rỗng/không có = ngày mới nhất).

    chi_moc=True: chỉ các MỐC CHÍNH (_MOC_NHATKY). Trả (ngày đã đọc, tối đa `toi_da`
    dòng CUỐI, tổng số dòng khớp) — ("", [], 0) nếu chưa có tệp nào."""
    cac_ngay = cac_ngay_nhat_ky()
    if not cac_ngay:
        return "", [], 0
    if ngay not in cac_ngay:
        ngay = cac_ngay[0]
    try:
        lines = (_tep["dir"] / f"hangdoi_{ngay}.log").read_text(
            encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ngay, [], 0
    if chi_moc:      # mỗi dòng: "HH:MM:SS  nội dung" → nội dung bắt đầu ở cột 10
        lines = [ln for ln in lines if ln[10:].lstrip().startswith(_MOC_NHATKY)]
    return ngay, lines[-toi_da:], len(lines)


# Lượt bấm AJAX (03/10/2026): middleware của server đặt một list vào đây trong lúc xử
# lý request; mọi dòng log() của CHÍNH request đó được chép thêm vào list để trả về
# trình duyệt làm thông báo nổi — trang không tải lại nên đây là chỗ thấy “⚠️ Chưa
# nhập link…”, “➕ Xếp hàng…”. Luồng worker của hàng đợi không mang context này.
capture: contextvars.ContextVar[list | None] = contextvars.ContextVar("log_capture",
                                                                     default=None)


def log(text: str) -> None:
    got = capture.get()
    if got is not None:
        got.extend(line for line in str(text).splitlines() if line.strip())
    with _print_lock:                       # nhiều luồng cùng in → khỏi lẫn dòng
        co_console = True
        for line in str(text).splitlines() or [""]:
            _ghi_tep(line)                  # ra tệp TRƯỚC: không có console vẫn phải ghi
            if co_console:
                try:
                    print(line, flush=True)
                except Exception:           # không có console (pythonw) → thôi in
                    co_console = False


class LogTail:
    """Vòng đệm các dòng nhật ký gần đây của MỘT hàng đợi.

    Vì sao cần: console của server nằm ở cửa sổ khác, mà GUI lại là TIẾN TRÌNH
    KHÁC HẲN — bấm “⬆ Đăng ngay” trên web thì hai chỗ đó không hay biết gì, nhìn
    vào chỉ thấy im lìm không rõ có chạy hay không. Vòng đệm này là nguồn chung để
    trang web hiện vài dòng cuối và GUI hỏi xin dòng mới qua /api/nhatky-dang.

    Mỗi dòng mang một SỐ THỨ TỰ tăng dần: bên đọc chỉ cần nhớ số cuối đã lấy rồi
    hỏi “có gì mới hơn số này không”, nên không đọc trùng, cũng không sót khi
    chậm nhịp (miễn chưa trôi khỏi vòng đệm).
    """

    _PCT = re.compile(r"Tải lên (\d{1,3})%")
    # Dòng mở/kết một việc → tiến độ % của việc trước không còn nghĩa gì nữa.
    _RESET = ("▶", "➕", "✅", "❌", "⛔", "⏹", "♻", "⏭")

    def __init__(self, maxlen: int = 200):
        self._lines: deque[tuple[int, str, str]] = deque(maxlen=maxlen)   # (số, giờ, nội dung)
        self._lock = threading.Lock()
        self._seq = 0
        self._percent: int | None = None
        self._pct_step = -1

    def add(self, text: str) -> None:
        text = str(text).rstrip()
        if not text:
            return
        pct = self._PCT.search(text)
        with self._lock:
            if pct:
                # Tiến độ tải lên nhảy từng % → hàng trăm dòng mỗi video. Giữ số %
                # mới nhất cho thanh tiến trình, còn vào nhật ký thì mỗi mốc 10%
                # một dòng: đủ biết là còn sống mà không ngập ô nhật ký của GUI.
                self._percent = min(100, int(pct.group(1)))
                step = self._percent // 10
                if step == self._pct_step:
                    return
                self._pct_step = step
                text = f"⬆ Tải lên {self._percent}%"
            elif text.startswith(self._RESET):
                self._percent, self._pct_step = None, -1
            self._seq += 1
            self._lines.append((self._seq, datetime.now().strftime("%H:%M:%S"), text))

    def since(self, seq: int) -> tuple[int, list[str]]:
        """Các dòng mới hơn `seq` → (số thứ tự cuối, nội dung KHÔNG kèm giờ).

        Không kèm giờ vì bên đọc (GUI) tự đóng dấu thời gian của nó.
        """
        with self._lock:
            return self._seq, [t for n, _, t in self._lines if n > seq]

    def tail(self, n: int = 8) -> list[str]:
        """n dòng cuối, có kèm giờ — dùng để hiện trên trang web."""
        with self._lock:
            return [f"{when}  {t}" for _, when, t in list(self._lines)[-n:]]

    @property
    def seq(self) -> int:
        with self._lock:
            return self._seq

    @property
    def percent(self) -> int | None:
        return self._percent


# Dòng tiến độ của bước đang chạy (tải, nhận diện) → nhãn % ở bảng tập (viec_tap).
_PCT_BUOC = re.compile(r"\s*(?:⏳ Nhận diện|đang tải)\s+(\d{1,3})%")


# Mã thoát "app Bili23 lỗi" của runner (run_episode.APP_LOI, 09/12/2026) — khai ở đây vì
# steps.py import jobs (không ngược lại); steps.APP_LOI_CODE lấy lại từ đây.
APP_LOI_CODE = 75


# ── Mô tả công việc ─────────────────────────────────────────────────────────
@dataclass
class Step:
    label: str
    argv: list[str]
    cwd: str | None = None
    env: dict | None = None
    # Mã thoát được coi là "bỏ qua có chủ ý" chứ không phải lỗi (vd bước chuẩn bị
    # input.txt trả mã dừng khi bản dịch còn thiếu đoạn → dừng tập này, không phải hỏng).
    soft_fail_codes: tuple[int, ...] = ()
    # Mã thoát nghĩa là "bước này chưa xong nhưng các bước SAU vẫn chạy được" (03/10/2026:
    # SEO hỏng thì vẫn tạo giọng + video, chỉ không tự đăng). Không gọi on_success.
    continue_codes: tuple[int, ...] = ()
    # True: bước này lỗi/dừng với BẤT KỲ mã nào thì ghi nhận rồi chạy tiếp bước sau
    # (17/10/2026: một việc ⏩ = một ĐỢT gồm nhiều tập, mỗi tập một bước — tập hỏng
    # không được kéo cả đợt dừng theo). Không gọi on_success cho bước hỏng.
    continue_on_fail: bool = False
    # Mã thoát nghĩa là "nguồn hỏng, chạy tiếp tập sau cũng vô ích" (03/12/2026: sáu link
    # Bilibili đã xoá lỗi liên tiếp trong 7 giây rồi máy tắt như xong hết): việc này hỏng
    # VÀ cả hàng đợi TẠM DỪNG tại đây — các việc sau giữ nguyên chờ, ⏻ không tắt máy —
    # cho người dùng sửa link rồi bấm ▶ Tiếp. Xét TRƯỚC continue_on_fail/soft_fail.
    pause_codes: tuple[int, ...] = ()
    # Gọi sau khi bước này CHẠY XONG KHÔNG LỖI. Dùng để nối việc sang hàng đợi khác
    # (dựng video xong → xếp việc đăng YouTube vào upload_runner) mà không bắt hàng
    # đợi chính đứng chờ. Lỗi trong callback không được làm hỏng công việc.
    on_success: Callable[[], None] | None = None
    # Gọi khi bước này KHÔNG xong (lỗi, dừng ⛔, hay pause_codes) — không gọi khi người
    # dùng bấm ⏹/⏭. 08/12/2026: nút "⏬ Tải hết trước": việc tải của tập hỏng thì bỏ luôn
    # việc "các bước còn lại" của tập đó đang chờ phía sau, khỏi vấp link hỏng lần hai.
    on_fail: Callable[[], None] | None = None
    # Chỉ gọi on_fail khi mã thoát nằm trong đây (None = mọi mã lỗi). 09/12/2026: lỗi TẠI APP
    # Bili23 (mã 75) thì link vẫn tốt → giữ việc còn lại của tập, chỉ link hỏng (76) mới bỏ.
    on_fail_codes: tuple[int, ...] | None = None


@dataclass
class Job:
    id: int
    title: str
    steps: list[Step]
    # Việc NHẸ (xem trước, kiểm tra nhanh): vẫn xếp hàng chạy bình thường nhưng
    # KHÔNG tính vào heavy_busy() — bấm một nút xem kế hoạch mà bị coi là "đã
    # chạy xong mẻ" rồi 1 phút sau ⏻ tắt máy / 🌙 ngủ thì vô lý.
    light: bool = False
    # 13/12/2026 (user: "⏬ Nạp link & tải hết mà máy tắt — nút này không được tắt máy; chỉ ▶ Chạy
    # các tập đã nạp / ⏩ Nạp file máy & chạy ngay xong hoặc lỗi mới tắt"): tat_may=False = việc
    # NẶNG nhưng KHÔNG được kích hoạt ô ⏻/🌙 (power.py); xong đợt thì hàng đợi tự báo tổng kết.
    tat_may: bool = True
    # Các số tập việc này làm (nếu biết lúc xếp) — để ⏩ Chạy tiếp không xếp thêm
    # việc cho tập ĐÃ nằm trong hàng đợi (bấm ⏩ hai lần, hay nút ⏩ ở ô Nguồn rồi ⏩
    # ở khối tập). Rỗng = không rõ (nguồn là link mới, số do runner cấp lúc chạy).
    episodes: tuple[str, ...] = ()
    status: str = "queued"        # queued | running | done | failed | stopped
    step_index: int = 0
    created: str = field(default_factory=lambda: datetime.now().strftime("%H:%M:%S"))
    started: str = ""
    finished: str = ""
    message: str = ""
    # 04/12/2026: DÒNG LỖI CUỐI của bước hỏng/dừng (vd "❌ ffmpeg nối video lỗi." hay
    # "Error writing trailer: No space left on device") — bảng Kết quả của myvideo in
    # thẳng vào cột ⏱ Trạng thái, khỏi phải mò nhật ký mới biết vì sao đỏ.
    chi_tiet: str = ""

    def as_dict(self) -> dict:
        return {
            "id": self.id, "title": self.title, "status": self.status,
            "step_index": self.step_index, "step_total": len(self.steps),
            "step_label": (self.steps[self.step_index].label
                           if self.step_index < len(self.steps) else ""),
            "steps": [s.label for s in self.steps],
            "created": self.created, "started": self.started,
            "finished": self.finished, "message": self.message,
            "chi_tiet": self.chi_tiet,
        }


class JobRunner:
    """Hàng đợi + worker. Bốn nút điều khiển: chạy, tạm dừng, bỏ việc đang chạy,
    dừng hẳn (xoá cả hàng đợi)."""

    def __init__(self, tail: "LogTail | None" = None):
        self._pending: deque[Job] = deque()
        self._history: deque[Job] = deque(maxlen=40)
        self._current: Job | None = None
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._paused = False
        # Lý do hàng đợi TỰ tạm dừng (pause_codes) — "" khi người dùng bấm ⏸ hay đang chạy.
        # power.py tra paused_by_error() để không tắt máy; trang web hiện nguyên câu này.
        self._pause_reason = ""
        self._step_tail: deque[str] = deque(maxlen=20)   # vài dòng cuối của bước đang chạy
        self._skip_current = False
        self._ids = itertools.count(1)
        self._dot_khong_tat: list[Job] = []   # việc tat_may=False đã xong của đợt đang chạy
        # Vòng đệm nhật ký RIÊNG của hàng đợi này (có thể không có). Mọi dòng của
        # hàng đợi phải đi qua self.note() thì vòng đệm mới đủ, đừng gọi log() thẳng.
        self._tail = tail
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    # ── API cho tầng web ────────────────────────────────────────────────────
    def note(self, text: str) -> None:
        """Ghi một dòng nhật ký MANG DANH hàng đợi này: console + vòng đệm riêng."""
        log(text)
        if self._tail is not None:
            try:
                self._tail.add(text)
            except Exception:       # nhật ký hỏng không được làm hỏng việc đang chạy
                pass

    def enqueue(self, title: str, steps: list[Step], light: bool = False,
                episodes: list[str] | tuple[str, ...] | None = None, tat_may: bool = True) -> Job:
        eps = tuple(str(e).strip().zfill(2) for e in (episodes or ()) if str(e).strip())
        job = Job(id=next(self._ids), title=title, steps=steps, light=light, episodes=eps,
                  tat_may=tat_may)
        with self._lock:
            self._pending.append(job)
        self.note(f"➕ Xếp hàng: {title} ({len(steps)} bước)")
        self._wake.set()
        return job

    def queued_episodes(self) -> set[str]:
        """Số tập của các việc ĐANG CHẠY hoặc CÒN CHỜ (chỉ việc có ghi số tập lúc
        xếp). ⏩ Chạy tiếp tra đây để không xếp trùng tập đã có việc."""
        with self._lock:
            out = {e for j in self._pending for e in j.episodes}
            if self._current is not None:
                out.update(self._current.episodes)
        return out

    def viec_tap(self) -> dict:
        """Cho bảng tập (17/12/2026): {"dang": số tập đang chạy, "cho": số tập còn chờ, "tien_do":
        "71%" nếu bước đang chạy có in %, "buoc": tên việc đang chạy}."""
        with self._lock:
            cur = self._current
            dang = set(cur.episodes) if cur else set()
            cho = {e for j in self._pending for e in j.episodes} - dang
            tien_do = ""
            for d in reversed(self._step_tail if dang else ()):
                if d.startswith("▶ Bước"):              # % của bước trước không còn nghĩa
                    break
                if m := _PCT_BUOC.match(d):
                    tien_do = m.group(1) + "%"
                    break
            return {"dang": dang, "cho": cho, "tien_do": tien_do,
                    "buoc": cur.title if cur else ""}

    def pause(self) -> None:
        self._paused = True
        self.note("⏸ Tạm dừng — việc đang chạy vẫn chạy nốt, chưa lấy việc mới.")

    def resume(self) -> None:
        self._paused = False
        self._pause_reason = ""
        self.note("▶ Chạy tiếp hàng đợi.")
        self._wake.set()

    def skip_current(self) -> None:
        """Bỏ việc đang chạy (kill tiến trình con), hàng đợi vẫn chạy tiếp."""
        with self._lock:
            proc, cur = self._proc, self._current
        if cur is None:
            return
        self._skip_current = True
        self.note(f"⏭ Bỏ việc đang chạy: {cur.title}")
        _terminate(proc)

    def stop_all(self) -> None:
        """Dừng hẳn: xoá hàng đợi + kill việc đang chạy."""
        with self._lock:
            dropped = len(self._pending)
            for job in self._pending:
                job.status = "stopped"
                job.message = "Đã huỷ khi dừng hàng đợi."
                self._history.appendleft(job)
            self._pending.clear()
            proc, cur = self._proc, self._current
        self._paused = False
        self._pause_reason = ""
        if cur is not None:
            self._skip_current = True
        self.note(f"⏹ Dừng hàng đợi (huỷ {dropped} việc chờ)." )
        _terminate(proc)

    def remove(self, job_id: int) -> bool:
        with self._lock:
            for job in list(self._pending):
                if job.id == job_id:
                    self._pending.remove(job)
                    job.status = "stopped"
                    job.message = "Đã bỏ khỏi hàng đợi."
                    self._history.appendleft(job)
                    return True
        return False

    def state(self) -> dict:
        with self._lock:
            return {
                "paused": self._paused,
                "pause_reason": self._pause_reason,
                "current": self._current.as_dict() if self._current else None,
                "pending": [j.as_dict() for j in self._pending],
                "history": [j.as_dict() for j in list(self._history)[:12]],
                "busy": self._current is not None,
                # Vài dòng cuối của BƯỚC ĐANG CHẠY (04/12/2026): bảng Kết quả hiện
                # "đang làm gì" + đọc % tiến độ từ đó.
                "tail": list(self._step_tail)[-4:],
            }

    def busy(self) -> bool:
        with self._lock:
            return self._current is not None or bool(self._pending)

    def paused_by_error(self) -> bool:
        """Hàng đợi đang TỰ tạm dừng vì một bước trả pause_codes (link nguồn hỏng).
        power.py: lúc này hàng đợi "rảnh" là rảnh giả — không được đếm ngược tắt máy."""
        return self._paused and bool(self._pause_reason)

    def _dung_vi_loi(self, job: Job, step: Step, code: int) -> None:
        """Bước trả pause_codes: đánh dấu việc hỏng + TẠM DỪNG cả hàng đợi, nói rõ vì sao."""
        chi_tiet = self._dong_loi()
        with self._lock:
            con = len(self._pending)
            self._paused = True
            if code == APP_LOI_CODE:
                # 09/12/2026: lỗi tại APP Bili23 (token 401 vì app lưu token mã hoá, app không
                # mở được, MCP tắt…) — link vẫn tốt, đừng bảo người dùng đi đổi link.
                self._pause_reason = (
                    f"⛔ {job.title}: app Bili23 lỗi (mã {code}) — link KHÔNG hỏng. "
                    + (f"{chi_tiet} " if chi_tiet else "")
                    + f"Hàng đợi TẠM DỪNG tại đây: {con} việc sau chưa chạy, máy KHÔNG tắt. "
                    "Mở lại app Bili23 (hoặc kiểm Cài đặt → MCP) rồi bấm ▶ Tiếp — việc của tập vẫn giữ.")
            else:
                self._pause_reason = (
                    f"⛔ {job.title}: tải nguồn KHÔNG được (mã {code}) — link đã xoá/sai mã. "
                    + (f"{chi_tiet} " if chi_tiet else "")
                    + f"Hàng đợi TẠM DỪNG tại đây: {con} việc sau chưa chạy, máy KHÔNG tắt. "
                    "Đổi link cho tập này (hoặc bỏ dòng tập) rồi bấm ▶ Tiếp.")
            reason = self._pause_reason
        job.status = "failed"
        job.message = (f"Bước “{step.label}” lỗi app Bili23 (mã {code}) — hàng đợi tạm dừng."
                       if code == APP_LOI_CODE else
                       f"Bước “{step.label}” lỗi nguồn (mã {code}) — hàng đợi tạm dừng.")
        job.chi_tiet = chi_tiet
        self.note(reason)

    def _goi_on_fail(self, step: Step, code: int = -1) -> None:
        """Bước không xong → gọi móc on_fail (nếu có, và mã thoát thuộc on_fail_codes);
        móc hỏng không làm hỏng hàng đợi."""
        if step.on_fail is None:
            return
        if step.on_fail_codes is not None and code not in step.on_fail_codes:
            return
        try:
            step.on_fail()
        except Exception as e:
            self.note(f"⚠️ Móc sau lỗi của bước “{step.label}” hỏng: {e}")

    def remove_episode(self, episode: str) -> list[str]:
        """Bỏ mọi việc CÒN CHỜ có ghi số tập này (08/12/2026, nút ⏬ Tải hết trước: link
        tập hỏng thì việc "các bước còn lại" của tập đó phía sau cũng vô ích). Việc đang
        chạy và việc không ghi số tập (đóng Bili23…) để nguyên. Trả về tên các việc đã bỏ."""
        ep = str(episode).strip().zfill(2)
        bo = []
        with self._lock:
            for job in list(self._pending):
                if ep in job.episodes:
                    self._pending.remove(job)
                    job.status = "stopped"
                    job.message = "Đã bỏ khỏi hàng đợi (link nguồn của tập hỏng)."
                    self._history.appendleft(job)
                    bo.append(job.title)
        for title in bo:
            self.note(f"🗑 Bỏ việc chờ: {title} — link nguồn tập {episode} hỏng.")
        return bo

    _DAU_LOI = ("❌", "⛔", "⚠", "Error", "error", "Lỗi", "lỗi", "Traceback", "No space")

    def _dong_loi(self) -> str:
        """Dòng đáng xem nhất trong vài dòng cuối của bước vừa hỏng (04/12/2026)."""
        dong = [d.strip() for d in self._step_tail if d.strip()]
        if not dong:
            return ""
        xau = [d for d in dong if any(k in d for k in self._DAU_LOI)]
        chon = (xau or dong)[-1]
        return chon if len(chon) <= 220 else chon[:217] + "…"

    def heavy_busy(self, chi_tat_may: bool = False) -> bool:
        """busy() nhưng BỎ QUA các việc `light` — nguồn sự thật cho ô ⏻
        (power.py và /api/trangthai): chỉ mẻ thật mới kích hoạt tắt máy.
        chi_tat_may=True: chỉ tính việc được phép tắt máy (bỏ việc ⏬ chỉ tải, tat_may=False)."""
        def tinh(j: Job) -> bool:
            return not j.light and (j.tat_may or not chi_tat_may)
        with self._lock:
            if self._current is not None and tinh(self._current):
                return True
            return any(tinh(j) for j in self._pending)

    def _tong_ket_khong_tat(self, job: Job) -> None:
        """Việc tat_may=False (⏬ chỉ tải) vừa xong: hết việc cùng loại đang chờ thì BÁO tổng kết
        cả đợt — tập nào tải được, tập nào lỗi — và nói rõ máy không tắt."""
        if job.light or job.tat_may:
            return
        with self._lock:
            self._dot_khong_tat.append(job)
            if any(not j.light and not j.tat_may for j in self._pending):
                return
            dot, self._dot_khong_tat = self._dot_khong_tat, []
        ten = lambda j: ("tập " + ", ".join(j.episodes)) if j.episodes else j.title  # noqa: E731
        xong = [j for j in dot if j.status == "done"]
        hong = [j for j in dot if j.status != "done"]
        if hong:
            self.note(f"⚠️ ⏬ Đợt chỉ tải đã chạy hết: {len(xong)}/{len(dot)} việc xong, "
                      f"{len(hong)} lỗi/dừng — " + "; ".join(
                          f"{ten(j)}: {j.chi_tiet or j.message or j.status}" for j in hong)
                      + ". Máy KHÔNG tắt (⏬ không bao giờ tắt máy).")
        else:
            self.note(f"✅ ⏬ Đợt chỉ tải đã XONG: {len(xong)}/{len(dot)} việc tải về máy. Máy KHÔNG "
                      "tắt (⏬ không bao giờ tắt máy) — 🎛 chỉnh trước từng tập rồi bấm ▶ Chạy các "
                      "tập đã nạp (nút đó chạy xong mới tắt máy nếu ô ⏻ đang bật).")

    # ── Worker ──────────────────────────────────────────────────────────────
    def _loop(self) -> None:
        while True:
            job = None
            if not self._paused:
                with self._lock:
                    if self._pending:
                        job = self._pending.popleft()
                        self._current = job
            if job is None:
                self._wake.wait(timeout=1.0)
                self._wake.clear()
                continue
            try:
                self._run_job(job)
            except Exception as e:                      # worker không được chết
                job.status = "failed"
                job.message = str(e)
                self.note(f"❌ Lỗi hàng đợi: {e}")
            finally:
                job.finished = datetime.now().strftime("%H:%M:%S")
                with self._lock:
                    self._history.appendleft(job)
                    self._current = None
                    self._proc = None
                self._skip_current = False
                try:
                    self._tong_ket_khong_tat(job)
                except Exception:                       # báo cáo hỏng không được giết worker
                    pass

    def _run_job(self, job: Job) -> None:
        job.status = "running"
        job.started = datetime.now().strftime("%H:%M:%S")
        self.note(f"▶ {job.title}")
        chua_xong = 0                 # bước continue_on_fail đã hỏng/dừng
        for i, step in enumerate(job.steps):
            job.step_index = i
            if self._skip_current:
                job.status = "stopped"
                job.message = "Đã bỏ giữa chừng."
                self.note(f"⏹ {job.title}: dừng ở bước “{step.label}”.")
                return
            self.note(f"── [{i + 1}/{len(job.steps)}] {step.label}")
            code = self._run_step(step)
            if self._skip_current:
                job.status = "stopped"
                job.message = f"Đã dừng ở bước “{step.label}”."
                job.chi_tiet = "Bạn bấm ⏹ Dừng / ⏭ Bỏ việc — tiến trình bị tắt giữa chừng."
                return
            if code != 0 and code not in step.continue_codes:
                self._goi_on_fail(step, code)
            if code in step.pause_codes:
                self._dung_vi_loi(job, step, code)
                return
            if code in step.continue_codes:
                self.note(f"⚠️ {job.title}: “{step.label}” chưa xong (mã {code}) — "
                          "vẫn chạy tiếp bước sau.")
                continue
            if code != 0 and step.continue_on_fail:
                chua_xong += 1
                self.note(f"⚠️ {job.title}: “{step.label}” "
                          f"{'dừng' if code in step.soft_fail_codes else 'lỗi'} (mã {code}) "
                          "— vẫn chạy tiếp tập sau.")
                continue
            if code in step.soft_fail_codes:
                job.status = "stopped"
                job.chi_tiet = self._dong_loi()
                job.message = f"Dừng ở bước “{step.label}” (mã {code}) — xem nhật ký."
                self.note(f"⛔ {job.title}: dừng ở “{step.label}” (mã {code}).")
                return
            if code != 0:
                job.status = "failed"
                job.chi_tiet = self._dong_loi()
                job.message = f"Bước “{step.label}” lỗi (mã {code})."
                self.note(f"❌ {job.title}: bước “{step.label}” lỗi (mã {code}).")
                return
            if step.on_success is not None:
                try:
                    step.on_success()
                except Exception as e:      # nối việc hỏng ≠ bước vừa chạy hỏng
                    self.note(f"⚠️ Không nối được việc sau bước “{step.label}”: {e}")
        job.step_index = len(job.steps)
        if chua_xong and chua_xong == len(job.steps):
            job.status = "failed"
            job.message = f"Không tập nào xong ({chua_xong} bước lỗi/dừng) — xem nhật ký."
            self.note(f"❌ {job.title} — không tập nào xong.")
            return
        job.status = "done"
        if chua_xong:
            job.message = f"Xong, nhưng {chua_xong}/{len(job.steps)} tập lỗi/dừng — xem nhật ký."
            self.note(f"⚠️ {job.title} — xong, {chua_xong}/{len(job.steps)} tập lỗi/dừng.")
        else:
            job.message = "Hoàn tất."
            self.note(f"✅ {job.title} — xong.")

    def _run_step(self, step: Step) -> int:
        self._step_tail.clear()
        try:
            proc = subprocess.Popen(
                step.argv, cwd=step.cwd, env=step.env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
                creationflags=CREATE_NO_WINDOW,
            )
        except Exception as e:
            self.note(f"❌ Không chạy được: {e}")
            return 1

        with self._lock:
            self._proc = proc
        het_buoc = _du_toc(proc.pid)
        try:
            for line in proc.stdout:                     # type: ignore[union-attr]
                line = line.rstrip("\r\n")
                if line.strip():
                    self._step_tail.append(line)
                    self.note(line)
            return proc.wait()
        finally:
            het_buoc.set()
            with self._lock:
                self._proc = None


def _du_toc(pid: int) -> threading.Event:
    """Không cho Windows hạ tốc bước đang chạy ngầm (scripts/du_toc.py). Trả về Event để báo hết bước."""
    try:
        from myvoice.scripts import du_toc
        return du_toc.theo_doi(pid)
    except Exception:             # chỉ là tối ưu: hỏng thì việc vẫn chạy như thường
        return threading.Event()


def _terminate(proc: subprocess.Popen | None) -> None:
    """Kết thúc việc đang chạy — phải diệt CẢ CÂY tiến trình, không riêng runner.

    Runner còn mở Firefox (dịch/SEO) và ffmpeg (render) làm tiến trình CHÁU;
    trên Windows terminate()/kill() chỉ chạm tới đúng runner, các cháu vẫn sống:
    profile Firefox bị khoá làm hỏng lần dịch sau, ffmpeg tiếp tục chiếm GPU và
    giữ file output. taskkill /T là cách chuẩn của Windows để quét cả cây.
    """
    if proc is None or proc.poll() is not None:
        return
    try:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       capture_output=True, creationflags=CREATE_NO_WINDOW)
    except Exception:
        pass
    deadline = time.time() + 5
    while time.time() < deadline and proc.poll() is None:
        time.sleep(0.2)
    if proc.poll() is None:       # taskkill không diệt được → ít nhất kill runner
        try:
            proc.kill()
        except Exception:
            pass


runner = JobRunner()

# Nhật ký RIÊNG của hàng đợi đăng — trang web hiện vài dòng cuối, GUI hỏi xin dòng
# mới qua /api/nhatky-dang. Chỉ hàng đợi đăng mới cần: hàng đợi chính in ra hàng
# nghìn dòng ffmpeg/Whisper, chiếu hết sang GUI thì ô nhật ký thành bãi rác.
upload_log = LogTail()

# Hàng đợi RIÊNG cho việc đăng YouTube, chạy SONG SONG với hàng đợi trên.
#
# Vì sao được phép song song trong khi cả file này chủ trương một worker: lý do có
# một worker là tranh chấp tài nguyên ĐỘC QUYỀN (GPU, profile Firefox, CPU cho
# ffmpeg). Đăng video chỉ tốn BĂNG THÔNG — không đụng cái nào trong số đó. Bắt tập
# sau đợi tập trước tải lên xong là để GPU nằm không hàng chục phút mỗi mẻ.
#
# Vẫn chỉ MỘT worker cho riêng hàng này: tải hai video cùng lúc chỉ chia nhỏ băng
# thông chứ không nhanh hơn.
upload_runner = JobRunner(tail=upload_log)

# Hàng đợi thứ BA: lên lịch đăng Facebook. Tách khỏi hàng đợi đăng YouTube để hai
# nơi chạy SONG SONG — dựng xong một tập là vừa đẩy lên YouTube vừa xếp lịch Page,
# không ai đợi ai, và hàng đợi chính đi tiếp tập sau ngay.
#
# Nhưng vẫn chỉ MỘT worker cho riêng hàng này, không được bỏ: hai lần chạy script
# Facebook cùng lúc sẽ cùng đọc "giờ lên lịch xa nhất" rồi cùng xếp vào ĐÚNG MỘT
# khung giờ — hai tập chồng lên nhau trên Page.
fb_log = LogTail()
fb_runner = JobRunner(tail=fb_log)
