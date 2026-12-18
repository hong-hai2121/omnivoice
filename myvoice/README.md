# myvoice

Thư mục này chứa các công cụ và dữ liệu tự viết thêm cho quy trình tạo video/lồng tiếng. Phần lõi của OmniVoice nằm ở các thư mục cấp trên; phần việc thực tế hằng ngày nằm chủ yếu trong `myvoice/`.

## Chạy

**Cách dùng chính: bản WEB.** Bấm đúp `myvoice\chay.bat` — server bật và trình
duyệt tự mở bảng điều khiển (xem `web/README.md`). GUI Tkinter cũ vẫn giữ nguyên,
mở bằng `myvoice\chay_gui.bat` khi cần.

Trong VS Code thì mở `myvoice/chay.py` bấm ▶ Run (hoặc F5 → “▶ myvoice — bảng
điều khiển WEB”); nút ▶ của VS Code không chạy được file .bat.

**Tắt app = trả VRAM (09/11/2026, user chốt; áp cho cả myvoice lẫn myvideo).** Đóng cửa sổ
`chay.py` là tắt server **kèm cả cây tiến trình con** (runner → `run_tts`/`taogiong_srt.py`
đang giữ OmniVoice, Whisper → ffmpeg) bằng `taskkill /T` (`chay._tat_cay`),
không chỉ `terminate()` mỗi server như trước (Windows không tắt con theo cha nên model từng
nằm lại VRAM tới khi tắt máy). Hai lớp chốt, lớp nào cũng đứng riêng được: ① `_tat_cay` ở
hai launcher. ② hai server FastAPI có `on_shutdown` gọi
`stop_all()` ba hàng đợi (Ctrl+C ở chế độ `--console`). Server do tiến trình khác bật thì cửa
sổ không đụng tới (log báo). Test: `tests/test_tat_app_tra_vram.py`.

## Dịch qua Chrome Extension (Gemini) — mặc định; Firefox/Selenium là dự phòng

Từ 01/10/2026 bước dịch, dịch lại đoạn trống và SEO dùng **hồ sơ Chrome nào đã cài
extension `chrome_gemini_extension`** và đăng nhập Gemini — không cần Selenium hay
geckodriver. Ở khối **Dịch qua Gemini** hoặc **Nhận diện → Chạy cho những tập đã
tick** có hai ô loại trừ nhau: **Dịch bằng Chrome Extension (mặc định)** và **Dịch
bằng Firefox / Selenium (dự phòng)** — cách cũ giữ nguyên, chỉ bật khi muốn. Lựa
chọn lưu chung cho web và GUI Tkinter; việc đã xếp hàng trên web giữ lựa chọn tại
lúc xếp.

**Dự phòng tự động:** chọn extension mà extension không kết nối được (Chrome đóng,
chưa bấm Kết nối, chưa đăng nhập Gemini, cổng bận vì phiên khác…) thì nhật ký ghi
`⚠️ Chrome Extension không sẵn sàng…` rồi `🦊 DỰ PHÒNG: mở Firefox` và việc chạy tiếp
bằng Firefox như trước (cần Firefox đang đóng, profile đã đăng nhập). Chờ Chrome hỏi
lệnh tối đa 40 s trước khi dự phòng. Tắt bằng `OMNI_GEMINI_EXTENSION_FALLBACK=0`
(khi đó việc dừng và báo lỗi). Việc đang chạy Firefox không nhảy sang extension
giữa chừng, và ngược lại extension mất kết nối giữa chừng thì dừng, giữ tiến độ
(đoạn chưa xác nhận không tự gửi lại) — ⏩ chạy tiếp sau khi kiểm tra tab.

1. Mở `chrome://extensions`, bật **Developer mode** → **Load unpacked**.
2. Chọn thư mục [`chrome_gemini_extension`](../chrome_gemini_extension) ở gốc dự án (cùng cấp với `myvoice`).
3. Extension tự bật với **mã kết nối mặc định** `omnivoice-gemini-local` (máy chỉ chạy
   nội bộ, bridge chỉ nghe 127.0.0.1 nên không cần đổi). Muốn mã riêng: ghi vào
   `myvoice/.gemini_extension_token` hoặc đặt `OMNI_GEMINI_EXTENSION_TOKEN`, rồi dán
   cùng mã vào popup extension → **Lưu và kết nối**.
4. Đăng nhập Gemini trên hồ sơ Chrome đó. Vào tab **🧩 Extension** trên web
   (`/gemini-extension`) bấm **🔌 Kiểm tra kết nối**, rồi **🧪 Gửi thử** một đoạn
   tiếng Trung ngắn — nhật ký và kết quả hiện ngay trên trang (ép dùng extension,
   không dự phòng Firefox, không ghi file). Xong thì bấm Dịch ở Home như trước.

Giữ Chrome và tab Gemini mở; có thể đóng popup extension. Extension tự mở một
tab riêng cho phiên dịch, không yêu cầu đóng Chrome hoặc cài ChromeDriver. Trước
khi bấm Dịch, trạng thái “Đang chờ ứng dụng” là bình thường (extension thăm dò
chậm dần tới 5 s/lần khi ứng dụng chưa chạy). Chỉ cài extension trên MỘT hồ sơ
Chrome và chỉ chạy một phiên dịch extension tại một thời điểm — phiên thứ hai sẽ
dự phòng Firefox. Khi cập nhật mã extension, bấm **Reload** ở `chrome://extensions`,
rồi chạy công việc mới.

Extension chỉ thay phần điều khiển trình duyệt. Câu hướng dẫn, chia đoạn, lưu
DOCX từng đoạn, tiếp tục bản dịch dở, tô đỏ/kiểm tra và retry vẫn dùng lõi Python
cũ. Tab được giữ lại để đối chiếu khi xong. Bridge chỉ nghe `127.0.0.1:17863`, mã kết
nối mặc định cố định (xem trên; file `.gemini_extension_token` chỉ là tuỳ chọn ghi đè,
không đưa vào Git). Không cần API key Gemini.

Kiểm tra phần cầu nối và lưu DOCX: `venv\Scripts\python.exe -m unittest discover -s myvoice/tests -v`.
Kiểm tra extension đã cài trong Chromium với trang Gemini giả lập (dùng Playwright
sẵn ở `Desktop Automation/gptcode`):
`node --test "Desktop Automation/gptcode/tests/gemini-extension.test.mjs"`.

## Chạy script lẻ

Chạy từ thư mục gốc `OmniVoice/` để dùng đúng môi trường Python:

```powershell
venv\Scripts\python myvoice\scripts\<ten_script>.py
```

Một số script gọi `ffmpeg`/`ffprobe`, vì vậy hai lệnh này phải có trong `PATH`. Các script Gemini hoặc YouTube có thể cần cấu hình khóa/API riêng trong mã hoặc biến môi trường trước khi chạy.

## Bản đồ thư mục

| Đường dẫn | Nội dung |
| --- | --- |
| `Anh/` | Ảnh nguồn dùng cho hiệu ứng bong bóng. Không có script hiện tại tự đổi tên ảnh trong thư mục này. |
| `Anh/Pink.png` | Ảnh đặc biệt trong hiệu ứng bong bóng: luôn dùng cho bong bóng lớn nhất, mặc định không được chọn ngẫu nhiên. |
| `Backbround/` | Các PNG khung/nền để ghép video. Tên thư mục đang là `Backbround` và không nên tự đổi nếu chưa sửa các script tham chiếu. |
| `kịch_bản/` | Kịch bản, DOCX, dữ liệu gợi ý clip và các đầu ra như audio/video/thumbnail. |
| `mp4/` | Video nguồn (còn âm thanh) cho `video_xoatieng.py`. |
| `videodoc/` | Kho clip **dọc** để ghép video dọc; chuẩn hóa + đổi tên `_doc_*.mp4` bằng `doiten_video.py` (chế độ dọc). |
| `videongang/` | Kho clip **ngang** để ghép video ngang; chuẩn hóa + đổi tên `_ng_*.mp4` bằng `doiten_video.py` (chế độ ngang). |
| `voice/` | Kho giọng. **`voice/giong_mau/`** chứa file giọng mẫu (wav/mp3) + `.prompt.pt` đã dựng (từ 04/11/2026 gom riêng, không nằm lẫn với code; bài thật, web, app Thử giọng và myvideo cùng đọc). Ngoài ra: `thu_giong.py` (app Thử giọng) và `_thu_giong/` (kết quả nghe thử). (`VieNeu-TTS/` còn trên đĩa là kho clone của chế độ 🗣 VieNeu 04–09/11/2026 đã gỡ — không dùng, code ở nhánh `luu-sau-02-11-vieneu`.) |
| `YOUTUBE/` | Công cụ tạo thumbnail, SEO và đăng video YouTube. |
| `scripts/` | Các script xử lý TTS, audio, video và tài liệu. |

## Các script cần nhớ

| Script | Mục đích |
| --- | --- |
| `scripts/amain_taogiong_gui.py` | **Kho logic dùng chung; chạy thẳng file này là mở bản WEB (từ 05/09/2026). GUI Tkinter cũ vẫn mở được bằng `--gui` hoặc `chay_gui.bat`.** Cột trái: quy trình tạo kịch bản (① nhận diện giọng nói → ② dịch Gemini → ③ tạo `input.txt`). Cột giữa: tạo giọng — hàng radio **chế độ giọng**: **🎙 Clone** (OmniVoice nhái giọng mẫu, RTF ≈ 0,38, VRAM ~2,3 GB), **🗣 VieNeu** (từ 11/11/2026, phương án thứ 2: VieNeu-TTS giọng dựng sẵn — mặc định Ngọc Huyền — chạy CPU ngay trong phần mềm, không nạp OmniVoice, bước tạo giọng không dùng card màn hình; RTF ≈ 0,45, 48 kHz), 🎨 Thiết kế, 🔊 Mặc định; chế độ nhớ ở `taogiong_options.json` (khoá `mode`; GUI) / `web/web_settings.json` (web). `run_tts` nạp engine qua `nap_engine(mode)` / dỡ qua `do_engine` (một chỗ cho cả lượt nạp lại sau ASR). (Bản 🗣 VieNeu chạy GPU qua worker HTTP của 04–09/11/2026 đã gỡ — card RTX 4060 TDR; code ở nhánh `luu-sau-02-11-vieneu`. Bản 11/11/2026 là máy đọc CPU trong tiến trình: `scripts/taogiong_vieneu.py`.) Có tùy chọn **cắt bản 10–15 phút**, dựng **video ngang** và **video dọc**. |
| `scripts/taogiong.py` | Bản chạy dòng lệnh của quy trình clone giọng. |
| `scripts/taogiong_vieneu.py` | **Máy đọc VieNeu-TTS chạy CPU trong tiến trình** (11/11/2026) — phương án tạo giọng thứ 2 cạnh OmniVoice (chế độ `vieneu` của `nap_engine`; myvideo bước ③ `--engine vieneu`). Dùng nhánh ONNX torch-free của SDK nên import thẳng trong venv OmniVoice: không server, không tiến trình con, không chạm GPU. 25 giọng dựng sẵn, mặc định **Ngọc Huyền**, 48 kHz; đo trên i5-13400F: nạp ~9 s, RTF ≈ 0,45 (≈ 36 câu/phút), RAM ~1,3 GB. **Cần:** kho clone `voice/VieNeu-TTS` (import từ `src/`, không pip install gói `vieneu`) + hai gói trong venv: `venv\Scripts\python -m pip install sea-g2p==0.9.1 kaldi-native-fbank==1.22.3`; model ONNX (~450 MB) tự tải về cache HuggingFace lần đầu. Test: `tests/test_vieneu_cpu.py`. |
| `scripts/taogiong_kiemtra_audio.py` | Rà các đoạn WAV lỗi/spike sau khi tạo audio. |
| `voice/thu_giong.py` | **App Thử giọng** (Tk, menu dọc, từ 04/11/2026; tab 🗣️ VieNeu-TTS gỡ 09/11/2026). Trang 🎙️ **OmniVoice** (làm lại 07/11/2026 theo đúng khối *3 Cài đặt tạo giọng* của web): ① giọng mẫu trong `voice/giong_mau/` · ② **văn bản thử = ≈30 s đầu kịch bản mới nhất** trong `kịch_bản/` (thư mục tập tạo sau cùng có input, dừng ở cuối câu; ô *≈ giây* 10–120, ↻ lấy lại, ✎ về câu mẫu cố định, sửa tay được) · nút 🔊 Tạo & nghe / 🔁 tất cả giọng · hàng 🎧 Nghe: 🎤 mẫu gốc, ▶ clone, ⇄ mẫu → clone, **🎧 Bài thật (30 s)** = nút 🎧 Nghe thử của web (áp bộ số lên mẫu `voice/nghe_thu/` của `taogiong_nghethu.py`, nghe đúng giọng bài thật đang dùng) · ③ **Cài đặt giọng** dùng chung `taogiong_options.json` với GUI/web (🔗 đồng bộ): 🎚 mẫu giọng, hai cột thanh 🎵 tông | ⏩ tốc độ, 🔔 vang trường độ | cường độ, 🧒 thiếu niên | 🔆 sáng giọng, **🔊 âm lượng dB | 🔉 chuẩn âm** (hai ô mới, khoá `am_luong_db` / `chuan_am`); giải thích dài nằm trong tooltip. Bản clone lưu THÔ, chuẩn âm + âm lượng + tông/bộ lọc/tốc độ áp lúc phát (dựng ở luồng nền, cache `_thu_giong/_tocdo/`) nên đổi ô nào là nghe ngay. Test: `tests/test_thu_giong_giao_dien.py`. |
| `scripts/video_khung.py` | Dựng **video NGANG 1920×1080 KHÔNG KHUNG, GIỮ 1:1** (08/11/2026: user chọn "Ngang A" sau khi xem mockup vì bộ khung cũ Khung0/khung1/khung2 che mất ~52 % màn hình — PNG trong `Backbround/` để nguyên, không dùng; rồi chốt "giữ video nguồn gốc không cần phóng to" vì bản phủ kín phóng 1,27–1,3× nhìn mờ): ghép random clip trong `videongang/`, **không phóng** (`ZOOM` 1.0). Ô **✂ Che chữ Trung** (`che_chu_trung` trong `taogiong_options.json`, **mặc định TẮT** theo user): TẮT → giữ nguyên khung hình gốc, không cắt, logo góc trên phải cao 150 px; BẬT → bỏ **8 % mép trên + 13 % mép dưới** của clip (`CAT_TREN_MIN` / `CAT_DUOI_MIN` — clip kho và video tải xuống có **phụ đề Trung cháy sẵn ở đáy ≈ 89–97 % chiều cao** và watermark bilibili góc trên ≈ 1–7 %, trái hoặc phải vì có clip lật gương), phần thiếu lót **dải đen trên/dưới ≈ 113 px**, logo nằm gọn trong dải đen dưới bên phải khi dải ≥ `LOGO_THANH_MIN` 90 px (`lop_logo`). `loc_phu_kin(cw, ch, zoom, che)`: scale lanczos → crop → pad; phóng chỉ còn ở ô 🎞 video nguồn do người dùng chọn (kèm làm nét nhẹ `LAM_NET`; che + phóng ≥ `ZOOM_MIN` ≈ 1,27 thì hết dải đen). Màu logo chọn NGẪU NHIÊN trong kho `YOUTUBE/thumbnail/logo*.png`, tên + trạng thái che ghi vào `YOUTUBE_goc.json` (`logo`, `che`, `layout: "toanman"`, `goc: "raw"`) để bản dọc theo đúng. Đầu ra `<audio>_videodone.mp4`. **`source_dir=`** nhận 1 thư mục con hoặc **LIST thư mục con** (01/11/2026, ô "Nguồn ngang" bên GUI/web tick được nhiều): `gom_clip_kho` gộp clip của các thư mục đã tick rồi `build_playlist` xáo chung; rỗng/`(tất cả)` = cả kho (`taogiong_options.json` khoá `ngang_source` nay là list tên, chuỗi 1 tên cũ vẫn đọc được). **🎞 `source_video=`** (24/10/2026, ô “Lấy video tải xuống làm video nguồn” bên GUI/web): dùng MỘT video — video tải xuống của tập — thay kho clip: tắt tiếng gốc (không map audio), phóng to `source_zoom` (mặc định 120 %) rồi cắt giữa, kéo/nén thời lượng khớp audio (kẹp 0,5–2×, lệch hơn thì lặp/cắt). |
| `scripts/video_intro.py` | **🎬 Intro kênh ghép vào ĐẦU video ngang** (09/12/2026). Kho `myvoice/intro/*.mp4` (theo git: `.gitignore` có `!/myvoice/intro/*.mp4`; bản đầu `intro.mp4` = `Downloads/Intro_MimiAudio/intro_mimi_audio_20261209_170944.mp4`, 1920×1080 30 fps 11,2 s có tiếng) — `tim_intro()` lấy file **mới nhất**, đổi intro chỉ cần bỏ file mới vào. Ghép **ngay trong lượt ffmpeg** của `video_khung.build_video(intro=…)` (bước 4, bộ lọc `concat`: `loc_ghep`): intro scale/pad về 1920×1080, tiếng hai bên đổi mẫu về mức CAO hơn (`chon_am_thanh`: giọng 24 kHz mono + intro 44,1 kHz stereo → 44100 stereo), video chính (lặp vô hạn) `trim` đúng độ dài giọng rồi nối; `-t` = intro + giọng. **Video gốc cho bản dọc (`YOUTUBE_goc.mp4`) tách TRƯỚC chỗ ghép nên KHÔNG có intro**; `YOUTUBE_goc.json` ghi `intro` + `intro_dur` (mốc giờ YOUTUBE.mp4 = mốc gốc + intro_dur). Ô **🎬 Ghép intro** (`ngang_intro`, **mặc định TẮT từ 12/12/2026** — user chốt intro tắt, outro bật) ở Cài đặt video ngang web + GUI; thiếu file → cảnh báo, dựng không intro. Phụ đề ngang (`make_youtube_sub(bo_dau=)`) bỏ từ Whisper nghe trong đoạn intro rồi cộng lại mốc. Test `tests/test_video_intro.py` (có lượt dựng thật bằng lavfi, CPU). |
| `scripts/video_outro.py` | **🎬 Outro kênh ghép vào CUỐI video ngang** (12/12/2026) — bản sao của intro: kho `myvoice/outro/*.mp4` (`.gitignore` có `!/myvoice/outro/*.mp4`; bản đầu `outro.mp4` chép từ `intro/intro.mp4` để chạy được ngay), `tim_outro()` lấy file **mới nhất**. `thong_so`/`chon_am_thanh` dùng chung của `video_intro`. Ghép bằng **cùng một bộ lọc concat** với intro (`video_intro.loc_ghep_dau_cuoi(vi_intro, vi_outro, …)`: n = 1 + có intro + có outro; mẫu tiếng = mức cao nhất của giọng + intro + outro) trong `video_khung.build_video(intro=…, outro=…)` → bật một hay cả hai vẫn MỘT lượt ffmpeg; `-t` = intro + giọng + outro; `YOUTUBE_goc.mp4` không có outro, `YOUTUBE_goc.json` ghi `outro` + `outro_dur`. Ô **🎬 Ghép outro** (`ngang_outro`, **mặc định BẬT**) web + GUI, độc lập với ô intro — tắt ô nào thì không ghép clip đó. Phụ đề ngang `make_youtube_sub(bo_cuoi=)` bỏ từ Whisper nghe trong outro, khớp chữ trên phần giữa. Test `tests/test_video_outro.py`. |
| `scripts/video_khung0_tao.py` | **Không còn dùng khi dựng** (video ngang bỏ khung từ 08/11/2026; giữ để vẽ lại bộ nền cũ nếu cần). Vẽ thêm các kiểu **nền Khung0** cho video ngang (mèo, tông hồng; 08/09/2026) bằng PIL: `Backbround/Khung0 <tên>.png` (chấm bi, ca rô, dâu tây, hoa anh đào, kẹo sọc) CÙNG BỐ CỤC với `Khung0.png` gốc — 5 cụm trang trí đúng chỗ bản gốc, vùng logo/Subscribe để trơn vì nền ghép với khung1/logo/khung2. `--force` vẽ lại, `--xem` xuất ảnh ghép thử vào `Backbround/khung0_xemtruoc/`. Thêm kiểu = thêm hàm vào `KIEU`. |
| `scripts/video_doc.py` | Dựng **video DỌC 1080×1920 (KHÔNG khung)**: ghép random clip trong `videodoc/`, mux audio. Đầu ra `<audio>_doc.mp4`. (Đường cũ — chỉ chạy khi tắt ô 🖼 `doc_khung`.) |
| `scripts/video_bia.py` | **5 kiểu bìa kênh** quanh video nguồn (16/12/2026, chỉ myvoice): Hồng mèo, Đêm trăng sao, Kem ca rô, Xanh mây, Nền mờ + mèo. `kieu_cua_tap(số tập)` xáo ngẫu nhiên theo số tập: 4 tập liền nhau đủ 4 kiểu đang bật (kiểu nền mờ tạm tắt 17/12/2026, `KIEU_TAT`), hai tập kề không trùng, cùng tập luôn cùng kiểu (khung 🎛, video ngang, video dọc, dựng lại đều khớp). `ve_ngang(kiểu, ô)` vẽ bìa 1920×1080 vừa đúng ô video khi nguồn hẹp hơn 16:9 (dọc, vuông, 4:3). Mèo cắt từ intro, lưu ở `Backbround/meo/`. Thêm kiểu = thêm mục vào `KIEU`. Xem thử: `python scripts/video_bia.py [thư mục]`. |
| `scripts/video_doc_khung.py` | **Video DỌC từ VIDEO GỐC của bản ngang** (mặc định): `video_khung.build_video(goc_out=)` xuất thêm `YOUTUBE_goc.mp4` (nguyên cỡ clip, chưa cắt; json `goc`, `che`, `bia`). Bố cục từ 16/12/2026: tiêu đề tập ở trên, video ở giữa, hai mèo + "Nghe trọn tập tại Mimi Audio" ở dưới, nền là kiểu bìa của tập (`video_bia`, cùng kiểu video ngang). Nguồn ngang/vuông: dải 1080×1080 pixel gốc 1:1 (✂ che: 1080×852). Nguồn dọc: giữ trọn hình trong ô cao 1240, hai bên thấy bìa. `--xem-truoc` xuất ảnh 5 kiểu, `--tap` dựng một tập, `--kieu` ép kiểu. |
| `scripts/video_timclip.py` | Gợi ý đoạn clip ngắn từ kịch bản; cung cấp hàm cắt audio tại khoảng lặng cuối câu (dùng cho bước cắt % của video dọc/TikTok). |
| `videongang/video_xoatieng.py` (mở bằng `chay_xoatieng.bat`, không hiện console) | **GUI (mặc định)**: chọn nhiều video (mặc định mở ở Downloads) → xóa tiếng + **cắt đầy khung** về khung hình đồng nhất (Ngang 1920×1080 / Dọc 1080×1920), tùy chọn **cắt bỏ số giây đầu/cuối**, **phóng to** (mặc định 120%) và **lật** mỗi video → lưu vào thư mục đầu ra tùy chọn (mặc định `videongang/`) với tên tuần tự `<tiền tố><số>.mp4` (vd `nauan01.mp4`), tự nối tiếp số đang có, **giữ nguyên file gốc**. **Sổ theo dõi** `so_xoatieng.json` trong thư mục ra ghi từng video chờ/đang/xong/lỗi ngay khi làm → đóng cửa sổ giữa chừng, mở lại là **danh sách video chưa làm đã nằm sẵn trên bảng** (cùng cài đặt lượt trước, nhớ trong `videongang/video_xoatieng_caidat.json`), bấm **▶ Chạy** là làm tiếp; "➕ Thêm video…" nối thêm, video đã xong hiện mờ và tự bỏ qua; bảng cập nhật trạng thái từng video khi chạy; video đang dựng là `<tên>.part.mp4`, xong mới đổi thành `.mp4`. Cờ `--batch`: luồng cũ `mp4/` → `mp4_no_audio/` cho `video_ghepcuoi.py`. |
| `scripts/video_ghepcuoi.py` | Ghép video đã tắt tiếng với `kịch_bản/output.wav`. |
| `scripts/doiten_video.py` | Chuẩn hóa khung hình + xóa tiếng + đổi tên tuần tự. **GUI chọn chế độ NGANG** (`videongang/`→1920×1080, tag `_ng_`) **hoặc DỌC** (`videodoc/`→1080×1920, tag `_doc_`); hoặc CLI `--mode ngang|doc`. |
| `scripts/doiten_anh.py` | Chỉ đổi tên ảnh mới/chưa có tên số chuẩn trong `Anh/`; các file như `1.png`, `2.jpg` và `Pink.png` được giữ nguyên. Chạy trực tiếp sẽ đổi tên, thêm `--dry-run` để chỉ xem trước. |
| `scripts/video_bongbong.py` | Tạo/ghép hiệu ứng bong bóng; đọc ảnh trong `Anh/` và xử lý riêng `Pink.png`. Đầu ra mặc định nằm trong `scripts/hieuung/`. |
| `scripts/video_bongbong_gui.py` | Giao diện chọn video, ảnh, tên file xuất và các tham số hiệu ứng để chạy `video_bongbong.py` mà không sửa mã. Đầu ra luôn nằm trong `scripts/hieuung/`. |
| `scripts/video_gansub.py` | Gắn phụ đề vào video. |
| `scripts/nhandien_giongnoi.py` | Nhận diện audio/video tiếng Trung → văn bản (faster-whisper). |
| `scripts/xoa_rac_tap.py` | **🧹 Xoá rác** (17/12/2026): tập dựng xong chỉ giữ video dài, Short, TikTok; còn lại vào Thùng rác. Chi tiết ở `web/README.md`. |
| `scripts/duyet_truyen.py` | **🚦 Trang Duyệt truyện** (16/12/2026): phong cách kênh + điểm tối thiểu, 👍/👎, 🧪 chấm thử, 💡 AI gợi ý chỉnh phong cách. Việc duyệt thật ở `loc_the_loai.py`; chi tiết ở `web/README.md`. |
| `scripts/loc_the_loai.py` | **🚦 Lọc 4 nhóm thể loại từ đoạn 1** (15/12/2026): nhận diện khúc đầu → hỏi AI → ngoài nhóm thì bỏ tập, sang kịch bản sau. |
| `scripts/nhandien_gui.py` | Giao diện nhận diện giọng nói tiếng Trung; tự nạp sẵn `kịch_bản/tiengTrung.docx`, có nút gửi Gemini. |
| `scripts/dich_gemini.py` | Lõi gửi nội dung sang Gemini qua Firefox/Selenium (mở trình duyệt, gõ từng đoạn, lấy kết quả). Mỗi đoạn gửi một lần; gửi hết tập, đoạn vừa `(trống)` được gửi lại một lần trong **chat mới** với đề bài ngắn (`retry_blanks_in_new_chat`, tắt bằng `OMNI_GEMINI_BLANK_RETRY=0`) — dịch được thì TÔ ĐỎ để kiểm (nhãn "n đỏ" cột Dịch trang Nhận diện). Tập còn đoạn `(trống)` **hoặc** đoạn đỏ chưa ✔ kiểm thì DỪNG sau bước dịch (`blocking_chunks`): không tạo input / SEO / giọng / video / đăng cho tới khi lấp trống và bỏ đỏ rồi ⏩ chạy tiếp. Câu dẫn nhập Gemini hay chèn ("Bản dịch tiếng Việt mạch truyện:", "Dưới đây là bản dịch…:") được bỏ ngay khi nhận trả lời (`strip_lead_lines` trong `send_to_gemini`) và khi ghi docx (`save_results_docx`), nên `gemini_result.docx` sạch từ lúc lưu. |
| `scripts/dich_docx.py` | Dịch `tiengTrung.docx` qua Gemini → `gemini_result.docx`. |
| `scripts/dich_tachdoan.py` | Tách nội dung DOCX thành các đoạn (~1000–1500 ký tự, cắt ở cuối câu). |
| `scripts/dich_kiemtra.py` | Kiểm tra `gemini_result.docx` (bắt câu dẫn nhập/thừa) trước khi tạo audio. |
| `scripts/dich_lai_trong.py` | Lấp các đoạn còn `(trống)` trong `gemini_result.docx` của từng tập: mỗi đoạn gửi Gemini đúng một lần với đề bài ngắn `BLANK_RETRY_PROMPT` ("Dịch đi thẳng vào nội dung. Không giải thích thêm:" + nội dung, không câu hướng dẫn dài, không thẻ hư cấu — từ 15/09/2026), ghi thẳng vào đúng đoạn trống để kiểm (không sao lưu bản cũ nữa; trả lời còn nguyên tiếng Trung thì giữ "(trống)") (`--episode 98`, `--all`, `--dry-run`). Nút 🔁 trên trang Nhận diện gọi file này. |
| `scripts/dich_chuanbi_input.py` | Kiểm tra + bỏ cấu trúc `gemini_result.docx`, ghép nội dung → `kịch_bản/input.docx` cho TTS (Word; đoạn dịch nhờ câu nhắc được tô đỏ). Tự bỏ câu dẫn nhập Gemini hay chèn ("Bản dịch tiếng Việt mạch truyện:", "Dưới đây là bản dịch…:", kể cả khi dính giữa dòng) — `remove_lead_lines`, dùng chung cho mọi đường tạo input; gặp mẫu mới thì thêm vào `_LEAD_STARTS` / `_LEAD_INLINE_RE`. |
| `scripts/dich_input_docx.py` | Đọc/ghi/tìm file kịch bản TTS `input.docx` (từ 05/09/2026; đọc được cả `input.txt` cũ), tô đỏ đoạn dịch nhờ câu nhắc. Mọi script đều đi qua đây. |
| `YOUTUBE/tao_thumbnail.py` | Tạo thumbnail 1280×720 từ tiêu đề SEO hoặc DOCX. |
| `YOUTUBE/dien_tieu_de_thumbnail.py` | Ghép nền `thumbnail/khung nên.png`, tiêu đề/ảnh mèo/số tập và khung trên `thumbnail/khung trên.png` theo đúng thứ tự lớp; ảnh mèo từ `Anh/` được crop theo `thumbnail/ảnh.png`. Tạo PNG mới, không ghi đè ảnh gốc. 09/12/2026: **không dán logo** nữa (`DAN_LOGO = False`, `logo*.png` chỉ còn là khoá chọn màu khung); ảnh nền lấy qua `chon_anh_thumbnail()` — ưu tiên ảnh MỚI từ Pixabay, không được thì ảnh có sẵn trong `Anh/`. **Màu nhấn trong tiêu đề** (09/12/2026): từ nhấn và từ thường khác màu theo bộ màu `KIEU_CHU_BANG` (viền đen; không có bộ chữ đỏ, bỏ 16/12/2026); đánh dấu tay trong tiêu đề bằng `*từ*` hoặc `[cụm từ]` (`parse_emphasis`), không đánh dấu thì tự chọn từ có chữ số + cả dòng cuối khi ≥ 2 dòng (`emphasis_flags`, tắt bằng `EMPHASIS_AUTO = False`); vẽ từng từ bằng `_draw_rich_block` theo đúng công thức dòng của Pillow nên khớp hộp `fit_text` đã đo. **09/12/2026 (user: "chữ bé, màu chưa đủ tương phản")**: hộp chữ 5 mẫu nới gần hết lòng giấy (`TEXT_BOXES`), thẻ số / góc gấp / hoạ tiết góc là **ô cấm** (`BADGE_ZONES`, `TEXT_CAM`) — khối chữ căn giữa ngang, **trượt dọc** để né (`can_chu` → `_do_dong` đo mực đúng như vẽ, `_dat_khoi`); mẫu 2/4/5 còn hộp hẹp dự phòng (`TEXT_BOXES_HEP`), `can_chu_tot_nhat` thử cả hai lấy cỡ chữ lớn hơn; bố cục AI làm chữ nhỏ hơn 85 % cỡ tự ngắt thì `chon_bo_cuc` tự ngắt lại nhưng giữ cụm nhấn (`BOCUC_AI_TOI_THIEU`). Màu: bóng kem (vô hình trên giấy kem) → **bóng tối mềm** `TITLE_SHADOW` làm mờ Gaussian (`_ve_bong`), viền trắng 4→5, cam nhấn `TITLE_ACCENT` tươi hơn (250,96,10). |
| `YOUTUBE/tieu_de_bocuc.py` | **🤖 Hỏi AI bố cục tiêu đề thumbnail** (09/12/2026, user duyệt: phóng to cả dòng, hỏi tự động, bản dọc dùng lại dòng). Gửi MỘT tin cho AI đang kết nối (ô `gemini_backend` chung: Extension / Firefox / GPT CLI, mở chat mới như SEO) hỏi: xuống dòng ở đâu, cụm nào tô màu nhấn, dòng nào phóng to; trả JSON `{dong, nhan, to}`. AI chỉ quyết NGHĨA, code quyết HÌNH: `ngan_sach_dong()` đo hộp chữ hẹp/thấp nhất trong `TEXT_BOXES` (từ đáy thẻ số) + font tiêu đề → ngân sách **theo số dòng** (hiện 2 dòng ≤11 ký tự/dòng · 3 dòng ≤16 · 4 dòng ≤21; dòng to ≤16) vì cỡ chữ do dòng dài nhất quyết định — AI chọn số dòng ít nhất mà dòng dài nhất còn trong ngân sách (bản đầu báo một con số 23 nên AI dồn 19 ký tự một dòng → chữ bé); `kiem_tra` dựng lại dòng từ đúng chữ gốc (AI đổi chữ / quá số dòng → loại), cụm nhấn → cờ theo từ (tô quá nửa thì bỏ nhấn); `danh_dau` → TIÊU ĐỀ ĐÁNH DẤU: mỗi dòng một dòng (xuống dòng thật hoặc ` // `), `^` đầu dòng = dòng to (`BIG_LINE_SCALE` 1,25 trong renderer), `[cụm]`/`*từ*` = nhấn màu (cú pháp có sẵn). `lay_bocuc(folder, title, log)` dùng ở 3 chỗ gọi `add_title` của pipeline (`_make_thumbnail_for_folder`, `web/runners/run_thumbnail.py`, `dang_video_youtube._make_thumbnail`): tắt (`tieu_de_bocuc.json` `bat`, ô 🤖 khối Thumbnail web) / tiêu đề đã có dấu → giữ nguyên; cache `thumbnail_bocuc.json` trong thư mục tập (khoá `markup` sửa tay được, thêm `"sua_tay": true` để giữ; cache ghi `phien_ban` cũ hơn `PHIEN_BAN` thì hỏi lại) → không hỏi lại; AI hỏng / không kết nối → tiêu đề gốc, renderer tự ngắt dòng như cũ, **không bao giờ chặn bước thumbnail**. Renderer: `parse_title_markup` (thay `parse_emphasis`, vẫn giữ hàm cũ), `fit_text_lines` / `_fit_vertical_title_lines` chỉ tìm cỡ chữ cho dòng đặt sẵn (không vừa → rơi về `fit_text`), `_draw_rich_block(fonts=)` font riêng từng dòng (cùng font thì vị trí trùng công thức cũ). Web: nút “🤖 Thử bố cục với tiêu đề đang gõ” (`/thumbnail/bocuc/thu`) in tiêu đề đánh dấu để dán lại vào ô; GUI `thumbnail_gui` nút “🤖 Hỏi AI bố cục” điền thẳng vào ô tiêu đề. CLI: `python YOUTUBE/tieu_de_bocuc.py "<tiêu đề>"` (`--prompt` chỉ in câu hỏi). Test `tests/test_tieu_de_bocuc.py` (AI giả lập). |
| `YOUTUBE/anh_pixabay.py` | **🌐 Ảnh mèo mới từ Pixabay API** (09/12/2026): mỗi thumbnail gọi `https://pixabay.com/api/` theo từ khoá (mặc định `cat`, photo, safesearch, ≥1280 px), tải `largeImageURL` về `Anh/pixabay_<id>.jpg`, nhớ id đã dùng (`pixabay_da_dung.json`, hết 500 ảnh thì dùng lại từ đầu), cache kết quả tìm 24 giờ (`pixabay_cache.json`, điều khoản Pixabay). Key + từ khoá + ô bật ở `YOUTUBE/pixabay.json` (gitignore) — chỉnh trên web ở khối Thumbnail (ô 🌐, nút 🔌 Thử key) hoặc `python YOUTUBE/anh_pixabay.py --thu`. Lỗi mạng/key/hạn mức → tự dùng ảnh có sẵn, không chặn tập. |
| `YOUTUBE/anh_khuon_mat.py` | **🐱 Cắt ảnh quanh MẶT MÈO** (09/12/2026, user duyệt "hướng 1"): thay vì crop cover lấy tâm ảnh (ảnh mèo nằm ngang vào khung đứng hay mất đầu), mỗi ảnh có một điểm neo: mặt mèo (Haar `frontalcatface` + `_extended`, 4 cấu hình gộp phiếu, hộp phải nằm trong thân và đủ to) → thân mèo (YOLOv8n ONNX `models/yolov8n.onnx`, onnxruntime CPU, neo 28 % từ mép trên hộp) → mặc định (0,5 ; 0,35). `centering_cho()` đổi neo thành `centering` của `ImageOps.fit`; renderer gọi qua `photo_centering()` (tắt bằng `SMART_CROP = False`), lỗi gì cũng về cắt tâm như cũ. Cache theo ảnh ở `khuon_mat_cache.json`. Xem thử: `python YOUTUBE/anh_khuon_mat.py Anh --ve <thư mục>` (đỏ = mặt, xanh = thân, chấm vàng = neo). Cần `opencv-python-headless<5` (bản 5 bỏ CascadeClassifier). |
| `YOUTUBE/thumbnail_gui.py` | GUI nhập tiêu đề và số tập; tự chọn ảnh mèo ngẫu nhiên trong `Anh/`, có xem trước ảnh trước khi tạo thumbnail. Kết quả lưu trong `kịch_bản/output/` theo tên `thumbnail01.png`, `thumbnail02.png`, … |
| `YOUTUBE/seo_youtube_gemini.py` | Tạo nội dung SEO YouTube: đề bài SEO + đoạn trích đầu đi chung MỘT tin (01/11/2026, mốc `ĐOẠN TRÍCH TRUYỆN:` ở cuối), gửi qua Gemini hoặc GPT CLI theo ô cách dịch chung. |
| `YOUTUBE/dang_video_youtube.py` | Đăng video lên YouTube. |

## Lưu ý về thư mục `Anh/`

`video_bongbong.py` chỉ nạp các ảnh `.png`, `.jpg`, `.jpeg`, `.webp` rồi dùng chúng trong hiệu ứng. Nó **không đổi tên bất kỳ file nào**.

`Pink.png` được khai báo qua `FEATURE_IMAGE_NAME = "Pink.png"`. Khi cần đổi tên hàng loạt ảnh, phải dùng một script riêng và luôn loại trừ file này để tên `Pink.png` không thay đổi.

Script có sẵn cho việc này là `scripts/doiten_anh.py`. Các ảnh đã tên số chuẩn như `1.png`, `2.jpg` được giữ nguyên. Ảnh mới được sắp theo tên kiểu tự nhiên (ví dụ `2.png` trước `10.png`), giữ phần mở rộng và nhận số tiếp theo sau số lớn nhất hiện có:

```powershell
# Đổi tên thật
venv\Scripts\python myvoice\scripts\doiten_anh.py

# Chỉ xem danh sách thay đổi
venv\Scripts\python myvoice\scripts\doiten_anh.py --dry-run
```

## File kịch bản chuẩn trong `kịch_bản/`

Toàn bộ pipeline dùng thống nhất 3 file (không còn `noidungGemini.docx` cũ):

| File | Vai trò | Sinh ra bởi |
| --- | --- | --- |
| `tiengTrung.docx` | Văn bản tiếng Trung (中文) — nguồn để dịch | Nhận diện giọng nói (`nhandien_giongnoi`) |
| `gemini_result.docx` | Bản dịch tiếng Việt từ Gemini | Nút "Gửi Gemini" / `dich_docx.py` |
| `input.docx` | Văn bản cuối cho TTS (Word, giữ tô đỏ; tập cũ còn `input.txt` vẫn đọc được) | `dich_chuanbi_input.py` (kiểm tra + ghép) |

## Quy trình cơ bản

```text
audio/video tiếng Trung
  → nhandien_giongnoi (nhận diện)        → kịch_bản/tiengTrung.docx
  → dịch Gemini (dich_docx / nút Gemini) → kịch_bản/gemini_result.docx
  → dich_chuanbi_input (kiểm tra+ghép)   → kịch_bản/input.docx
  → taogiong_gui.py / taogiong.py        → kịch_bản/output.wav
  → video_khung.py  (ngang 1:1 không khung + logo nhỏ; ✂ che chữ Trung bật thì cắt mép + dải đen mỏng; 🎬 intro/ ghép đầu (video_intro.py, mặc định tắt) + outro/ ghép cuối (video_outro.py, mặc định bật)) → <audio>_videodone.mp4  (+ YOUTUBE_goc.mp4: video ghép nguyên cỡ, chưa cắt/logo)
  → video_doc_khung.py (dọc = video gốc trong ô giữa + bìa kênh theo tập + tiêu đề; mặc định) → facebook.mp4
  → video_doc.py    (dọc, không khung — đường cũ khi tắt 🖼 doc_khung)   → <audio>_doc.mp4
  → (tùy chọn) video_gansub.py / video_bongbong.py
```

Ba bước đầu (nhận diện → Gemini → input.docx) đã được tích hợp sẵn vào **cột trái** của `taogiong_gui.py`, nên thường chỉ cần mở một giao diện.

## Tạo giọng & video trong `taogiong_gui.py`

Giao diện chia 3 cột: **(1) quy trình tạo kịch bản · (2) điều khiển TTS · (3) nhật ký** (nút Chạy/Tạm dừng/Nghe thử nằm ở đầu cột nhật ký).

Khi bấm **▶ Chạy**, ngoài `output.wav` còn có các tùy chọn ở khung "Cài đặt":

- **🎵 Tông giọng** (bán cung, mặc định **+2** từ 20/10/2026; cùng ô bên web, khoá `pitch` trong `taogiong_options.json`): áp lên `output.wav` ngay sau khi ghép đoạn, trước chuẩn độ to, bằng ffmpeg `rubberband` (giữ tốc độ, giữ âm sắc người đọc; ffmpeg không có rubberband thì `asetrate`+`atempo`). Vì đổi ở audio gốc nên video ngang/dọc/TikTok, bản tăng tốc, trộn nhạc đều theo. Chỉ áp lúc **tạo** giọng: ♻ dùng lại audio thì giữ tông cũ (mức đã áp ghi ở `_pitch.txt` trong thư mục chunk; khác mức đang chọn thì nhật ký báo, bỏ tick ♻ để tạo lại). Nghe thử trước bằng `voice/thu_giong.py` (thanh 🎵 mở lên đúng mức này; kéo về 0 để nghe giọng gốc).
- **🔔 Tiếng vang / 🧒 Giọng thiếu niên** (từ 20/10/2026, bộ lọc giọng kiểu CapCut; khoá `vang_truong_do`, `vang_cuong_do`, `thieu_nien` trong `taogiong_options.json`, thang **0–100**, 0 = tắt; cùng ô bên GUI và web; lõi ở `scripts/hieuung_giong.py`): áp lên `output.wav` **cùng lúc với tông giọng**, trong một lần ffmpeg, nên video nào cũng theo và ♻ dùng lại audio thì giữ bộ lọc cũ (mức đã áp ghi ở `_hieuung.json` trong thư mục chunk). **Tiếng vang**: *trường độ* = độ dài đuôi vang (0 ≈ 0,25 s phòng nhỏ → 100 ≈ 3 s hội trường; 80 ≈ 1,8 s), *cường độ* = mức vang trộn vào (bật khi > 0) — làm bằng filter `afir` tích chập với đáp ứng xung tự sinh bằng numpy (tiền trễ + phản xạ sớm + đuôi nhiễu tắt dần, dải cao tắt nhanh hơn), không phải `aecho` (chỉ ra vài tiếng dội rời); `afir` không có đường trộn dry/wet riêng nên xung trực tiếp nằm ngay trong đáp ứng xung (dry/wet luôn khớp pha), sau đó `alimiter` ghìm đỉnh < 0,97 (có bù trễ) vì cộng vang vào giọng đã chuẩn độ to thì đỉnh vượt 1,0. **Thiếu niên**: giọng trẻ hơn = dời formant lên (100 → ×1,18) + nhỉnh cao độ (100 → +4 bán cung), làm bằng một lần `rubberband` (giữ formant) rồi `asetrate`+`atempo` để formant dời theo tỉ lệ khác cao độ; muốn đổi mức tối đa thì sửa `TN_FORMANT_MAX` / `TN_PITCH_MAX_ST`, còn độ vang sửa `VANG_*` đầu file. Nghe thử bằng `voice/thu_giong.py` (hai thanh 🔔 🧒 mở lên đúng mức bài thật; kéo về 0 để tắt). Thử lẻ một file: `venv\Scripts\python myvoice\scripts\hieuung_giong.py in.wav --vang 80 76 --thieunien 100 --sang 60`.
- **🔆 Sáng giọng** (từ 23/10/2026; khoá `sang_giong`, 0–100, 0 = tắt, **mặc định 0 từ 05/11/2026** — trước là 80 (chốt 23/10 cho clone ồm), hạ về 0 cùng tông/tiếng vang/thiếu niên theo chốt "tắt hết về mặc định" của user (đo M163: áp sáng 60 + vang 25/12 lên giọng đã sáng đẩy trọng tâm phổ 1100 → 1500 Hz, nghe mỏng + chói); clone mẫu tối thì bật tay hoặc chọn mẫu 🎚 "Sáng rõ"; cùng ô GUI/web/app Thử giọng; myvideo dùng chung lõi — xem cuối mục): trị giọng clone nghe "ồm ồm, không thanh". Đo trên giọng mẫu *ngọc huyền 01*: ~80 % năng lượng dồn vào 150–600 Hz, dải 2,5–5 kHz chỉ ~1 %, bản clone chép y nguyên (trọng tâm phổ ~500 Hz) nên đổi tông/tốc độ không sửa được. Bộ lọc là chuỗi EQ ffmpeg (mức 100 = highpass 110 Hz, cắt 230 Hz −6 dB, cắt 480 Hz −3 dB, nâng 3,2 kHz +6 dB, highshelf 6 kHz +6 dB; từ mức 50 thêm `aexciter` sinh họa âm 7–11,5 kHz bù phần model chỉ ra 24 kHz; mức nhỏ hơn nội suy; đo mức ~65 đưa trọng tâm phổ 507 → 863 Hz, mức 100 → 1172 Hz; sửa `SANG_*` đầu `hieuung_giong.py`), áp ở **hai chỗ**: lên `output.wav` cùng lúc với tông như hai bộ lọc trên, **và lên giọng mẫu trong bộ nhớ lúc dựng prompt clone** (`_voice_prompt` → `_eq_giong_mau`, không exciter; file mẫu không đổi, prompt lưu riêng `<mẫu>.sang<N>.prompt.pt`) — model nghe mẫu sáng thì phát âm sáng từ gốc, EQ output chỉ đánh bóng. Vì prompt đổi nên mức này vào chữ ký `_signature.txt`: đổi mức là sinh lại hết các đoạn (mức 0 giữ chữ ký cũ, tập đã tạo không bị sinh lại). Cùng ngày thêm `highpass=f=80` đứng trước bộ nén trong `SPEECH_COMPRESSOR`: dưới f0 giọng nam nên không đổi âm sắc, chỉ để tiếng ù dưới 80 Hz không kích bộ nén. App Thử giọng: thanh 🔆 áp EQ lên bản phát ngay, còn bấm Tạo thì EQ cả giọng mẫu và lưu bản thử thành `<giọng>_sang<N>.wav`. **myvideo** dùng chung lõi (`hieuung_giong.eq_giong_mau_tam` + `apply_fx_file`) nhưng cài đặt riêng: khoá `sanggiong` (mặc định 80) trong `myvideo/web/web_settings.json`, thanh kéo ở **khối ③ trang chính** (lưu cùng form chính; ô 🔊 Nghe thử ở đó phát bản mẫu đã EQ theo mức qua `/nghe/giong?sang=`, cache ở `myvideo/voice/_nghe_thu/`), bước ③ truyền `--sang` cho `taogiong_srt.py`; bên đó EQ giọng mẫu lúc dựng prompt (`<giọng>.sang<N>.prompt.pt`) rồi EQ **audio tổng** `_vi_audio.wav` sau khi trộn (từng câu không EQ riêng), mức đã dùng ghi vào `_vanban.json` nên đổi mức là bước ③ đọc lại toàn bộ câu. Từ 24/10/2026 myvideo cũng **dùng chung kho giọng** này: ô chọn giọng bước ③ liệt kê `myvoice/voice/giong_mau` trước (từ 04/11/2026 giọng mẫu nằm trong thư mục con này; cộng file chỉ có trong kho cũ `myvideo/voice`; trùng tên thì myvoice thắng), `taogiong_srt.py` tìm giọng theo cùng thứ tự, nên `.prompt.pt` / `.sang<N>.prompt.pt` đã dựng bên này bên kia dùng lại luôn; cài đặt (giọng đang chọn, ⭐) vẫn riêng từng bảng. Cùng ngày **gộp code trùng**: `taogiong_srt.py` không còn chép lại nạp model / trả VRAM / dựng prompt / đọc câu mà import thẳng `load_omnivoice`, `_tra_vram`, `_do_omnivoice`, `_voice_prompt`, `_generate_chunk` của `amain_taogiong_gui` (app Thử giọng và `run_tts` cũng nạp model qua `load_omnivoice`); và **mang nốt chức năng myvoice sang myvideo**: cân mức giữa các câu (`_balance_chunk_levels` trong `mix_audio`), nén nhẹ + chuẩn −14 LUFS (`_loudnorm_file` + `SPEECH_COMPRESSOR`) trên `_vi_audio.wav`, tông giọng 🎵 + tiếng vang 🔔 + thiếu niên 🧒 (khoá `pitch`, `vang_truong_do`, `vang_cuong_do`, `thieu_nien` trong `web_settings.json`, ô ở khối ③, mặc định 0) áp cùng lúc với 🔆 trước khi chuẩn độ to — đúng thứ tự `run_tts`. (Chế độ 🗣 VieNeu của myvideo 04–09/11/2026 đã gỡ cùng myvoice — code ở nhánh `luu-sau-02-11-vieneu`.) **🔉 Chuẩn âm — GỠ HẲN 10/11/2026 (user: bỏ luôn chuẩn hoá −14 LUFS; bản trộn nhạc TikTok cũng chỉ qua bộ chặn đỉnh); trước đó là tuỳ chọn, mặc định TẮT từ 05/11/2026** (user "bỏ chuẩn âm đi luôn" sau khi nghe bản chuẩn âm to hơn mẫu thô 6 dB và ồm: khoá `chuan_am` myvoice (ô 🔉 mục Cài đặt GUI / web, app Thử giọng theo) và `chuanam` myvideo (ô khối ③); tắt = không nén SPEECH_COMPRESSOR, không loudnorm −14 LUFS, không neo −18 dBFS (`_balance_chunk_levels(moc=False)` chỉ cân mức tương đối giữa đoạn), bước ④ myvideo nhận `--tts-lufs 0` = không chuẩn lại giọng đọc; bật lại là y như trước. Test `tests/test_chuan_am.py`.) **Từ 09/11/2026 myvideo mang nốt trọn bộ cài đặt giọng của myvoice sang** (user: "mang các cài đặt giọng nói qua bên myvideo nữa"): khối ③ có thêm 🎚 **Mẫu giọng** (bảng `hu.MAU_GIONG` chung, JS điền 5 ô, server không lưu), 🔊 **Âm lượng (dB)** (khoá `am_luong_db` cùng tên myvoice → `taogiong_srt.py --am-luong`, cộng ở bước cuối sau tông/bộ lọc/chuẩn âm — hậu kỳ gom vào `taogiong_srt.hau_ky_audio`, cùng thứ tự `run_tts`), và 🎧 **Nghe thử cài đặt** trên ~30 s giọng THẬT của video đầu đợt mới nhất đã chạy bước ③ (`myvideo/taogiong_nghethu_srt.py` — bản của `scripts/taogiong_nghethu.py` lấy mẫu từ `<base>_vi_tts/0001.wav…` + sổ `_vanban.json`, lưu `myvideo/voice/_nghe_thu/caidat/`, áp bằng đúng `hau_ky_audio`; route `POST /nghethu` + `GET /nghe/caidat`; tên module khác bên myvoice vì hai thư mục cùng nằm trong `sys.path`). Các ô 🎵🔔🧒 dời ra khỏi khối giọng mẫu vào khối "cài đặt giọng" riêng. Test `tests/test_myvideo_caidat_giong.py`.
- **🔊 Âm lượng** (từ 06/11/2026; khoá `am_luong_db` trong `taogiong_options.json`, đơn vị **dB**, −10 … +20, bước 0,5, **mặc định 0** = giữ nguyên; cùng ô bên GUI (chung hàng với 🔉 Chuẩn âm) và web (mục "Cài đặt tạo giọng")): cộng thẳng **một mức gain** lên cả `output.wav` — không nén, không đo/ép LUFS như 🔉 Chuẩn âm; dùng khi tắt chuẩn âm mà giọng gốc nghe nhỏ. Áp ở bước **cuối cùng** (sau tông, bộ lọc và chuẩn âm nếu bật — đặt trước `loudnorm` thì bị kéo về −14 LUFS mất) bằng filter `volume`; mức dương kèm `alimiter` trần 0,97 để ghi 16-bit không vỡ tiếng (đỉnh còn dưới trần thì bộ chặn không đụng gì), thời lượng không đổi. Nhật ký ghi độ to trước → sau (đo bằng `ebur128`, nhanh hơn lượt đo của `loudnorm` ~10 lần) và cảnh báo khi độ to lên **hụt ≥ 1 dB** so với số đã cộng (bộ chặn đang đè cả câu → tiếng bẹt, nên hạ mức). Mốc đo 06/11/2026 trên F169/E168 (giọng VieNeu lúc đó, chuẩn âm tắt): gốc ≈ **−19,6 LUFS**, đỉnh −0,5 dBFS; **+6 dB → −13,6 LUFS** (sát mốc −14 của YouTube/TikTok/Facebook, lên đủ số), +9 dB → −11,4 (hụt 0,8), +12 dB → −10,2 (hụt 2,6, có cảnh báo). Vì đổi ở audio gốc nên video ngang/dọc/TikTok, bản tăng tốc đều theo (bản TikTok **có trộn nhạc nền** vẫn được chuẩn về −14 LUFS sau khi trộn nên không theo ô này). Chỉ áp lúc **tạo** giọng: ♻ dùng lại audio thì giữ mức cũ (mức đã cộng ghi ở `_amluong.txt` trong thư mục chunk; khác mức đang chọn thì nhật ký báo), và bản đã cộng 🔊 thì luồng ♻ không đo/chuẩn âm lại (đo sẽ lệch −14 đúng bằng số dB đã cộng → nén lần hai). Không vào chữ ký nên đổi mức không sinh lại các đoạn. Lõi: `parse_amluong` / `amluong_chain` / `apply_amluong_file` trong `scripts/hieuung_giong.py` (thử lẻ: thêm `--amluong 6`); app Thử giọng chưa có thanh này. Test `tests/test_am_luong.py`.
- **🎧 Nghe thử cài đặt giọng** (từ 06/11/2026; nút **🎧 Nghe thử** trong hàng "Cài đặt tạo giọng" của web; lõi `scripts/taogiong_nghethu.py`): áp tông + 4 bộ lọc + chuẩn âm + âm lượng **đang hiện trên form** (chưa cần lưu) lên một **mẫu ~30 giây giọng thật** rồi phát ngay trong trang; bấm một lần rồi thì đổi ô giọng nào (kể cả chọn 🎚 mẫu giọng) là tự dựng + phát lại. **Mẫu gốc** ghép từ các câu đầu trong `<tập>/output_chunks/` — bản model sinh ra, CHƯA qua tông/bộ lọc/chuẩn âm/âm lượng (`output.wav` thì đã qua nên không dùng được) — bằng đúng các hàm của bài thật (cân mức giữa câu → cắt mép → nghỉ theo dấu câu), đủ 30 s thì dừng ở cuối câu (câu cuối kéo quá 36 s mới cắt + vát); không cần GPU, ~1 s. **Lưu riêng** ở `voice/nghe_thu/` (`mau_goc.wav` + `mau_goc.json`, ngoài `kịch_bản/`) nên xoá tập / xoá hết kịch bản mẫu vẫn còn. **Chọn tập**: trong các tập đã có giọng, xếp theo lúc tạo thư mục, các tập tạo cách nhau dưới 6 giờ (`DOT_CACH_GIO`) là một đợt → lấy tập **đầu tiên của đợt mới nhất** (không chia theo ngày lịch vì hay làm vắt qua nửa đêm). **Thay mẫu**: khi tập được chọn khác tập của mẫu đang lưu, hoặc tập đó tạo lại giọng bằng giọng/văn bản khác (`_signature.txt` đổi) — bản cũ bị ghi đè, chỉ còn một mẫu; kiểm ở cuối bước tạo giọng của mỗi tập (`run_tts`, nhật ký có dòng "🎧 Mẫu nghe thử: lấy … tập N (thay mẫu tập M)") và mỗi lần bấm 🎧. Đợt mới chưa tập nào có giọng thì vẫn dùng mẫu cũ. Bản đã áp cài đặt lưu `xt_<mã>.wav` cùng thư mục (giữ 6 bản mới nhất, cùng bộ số thì phát lại ngay, đổi mẫu là xoá hết). Từ ngày này `run_tts` còn ghi `_giong.json` (chế độ + tên giọng) vào thư mục chunk để dòng "Mẫu: tập N · 31 s · giọng X" nói được mẫu đọc bằng giọng nào và web báo khi nó khác giọng đang chọn. **Lệch duy nhất so với bài thật**: 🔆 Sáng giọng ở chế độ Clone còn EQ cả giọng mẫu lúc sinh câu — phần đó mẫu giữ ở mức của tập (web báo khi lệch). Chạy lẻ: `venv\Scripts\python myvoice\scripts	aogiong_nghethu.py --pitch 1 --sang 80 --amluong 5`. GUI Tk chưa có nút này. Test `tests/test_nghe_thu.py`.
- **🎬 Tự dựng video** (ngang): dựng video 1:1 không khung từ **audio full** (từ 08/11/2026 không còn khung trang trí, không phóng to). **✂ Che chữ Trung cháy sẵn** (`che_chu_trung`, ô ở khối 4 trang Giọng nói, **mặc định tắt**): tắt = giữ nguyên khung hình gốc, logo góc trên phải; bật = cắt 8 % mép trên + 13 % mép dưới, dải đen mỏng trên/dưới, logo trong dải dưới; áp cho cả bản dọc (dải 1080×852 thay vì 1080×1080) → TikTok/Short theo. GUI Tk chưa có ô này (chạy như tắt).
- **📱 Video dọc** (mặc định bật): dựng video dọc từ **audio full** (muốn ngắn hơn thì đặt **%** audio, cắt ở cuối câu). Nguồn hình video dọc (Facebook) chọn theo thứ tự ưu tiên:
  - **📁 Ghép từ thư mục con videodoc** (theo `videodoc/input.txt`): ghi TÊN 1 thư mục con của `videodoc/` vào file `videodoc/input.txt` → ghép random clip trong thư mục chủ đề đó. Sửa file = đổi nguồn cho tương lai (không cần đụng code). File rỗng/không hợp lệ → tự dùng cả kho `videodoc/`.
  - **♻ Dùng lại video ngang** (YouTube.mp4) đã dựng, phóng to khớp chiều cao dọc + cắt giữa.
  - Không tick gì → ghép random cả kho `videodoc/`. Mọi trường hợp đều áp **audio của video dọc/Facebook**.
- **📱 YouTube Short** (`make_short`): ≤2:50 đầu, không nhạc nền, đăng sau bản chính 1 giờ. Bật TikTok thì cắt từ `tiktok.mp4`; **tắt TikTok (mặc định từ 18/12/2026)** thì cắt thẳng từ video dọc full (~8 giây/tập). Tập đã đăng: tick tập rồi ▶ là dựng bù Short (dùng lại bản dọc `[Full] …`) và tự xếp lượt đăng Short.

## GUI hiệu ứng bong bóng

Chạy giao diện bằng lệnh sau:

```powershell
venv\Scripts\python myvoice\scripts\video_bongbong_gui.py
```

Chế độ **Ghép trực tiếp** tạo MP4 có bong bóng và giữ âm thanh video. Chế độ **MOV trong suốt** tạo lớp bong bóng có alpha để ghép ở bước khác. GUI luôn giữ `Pink.png` làm ảnh của bong bóng lớn nhất nếu file này có trong thư mục ảnh. Mọi file xuất được lưu tại `scripts/hieuung/`; nếu trùng tên, renderer tự thêm `_2`, `_3`, … thay vì ghi đè file cũ.

Tùy chọn **Dùng từng ảnh một lần và tự dừng khi đã hết ảnh** không dùng giới hạn thời gian đặt sẵn: mỗi ảnh thường xuất hiện một lần rồi MOV kết thúc sau khi bong bóng cuối bay hết và mờ tan. `Pink.png` vẫn là bong bóng đặc biệt. Tùy chọn này chỉ dùng với MOV nền trong suốt vì MP4 ghép trực tiếp không thể dài hơn video nguồn.

## Trước khi chạy một script mới

1. Mở phần cấu hình ở đầu file: nhiều script đặt sẵn thư mục input, output và tùy chọn xử lý.
2. Kiểm tra đầu vào/đầu ra để tránh ghi đè file đang dùng.
3. Với các script xử lý hàng loạt, thử trên một bản sao dữ liệu trước.

Tài liệu chi tiết hơn về pipeline TTS cũ nằm tại [`HUONG_DAN_SCRIPT_TU_VIET.md`](HUONG_DAN_SCRIPT_TU_VIET.md).
