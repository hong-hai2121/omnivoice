# MOSS-Transcribe-Diarize 0.9B và Whisper large-v3: bản thử 3 phút (13/12/2026)

Video thử: 【我家超市连通了大唐】…, 3 phút đầu, làm chậm ×0.8 (audio dài 3 phút 45 giây).

- Bản Whisper: `../output/<tên>/thu3p/BAN_THU_XONG_x0.8.mp4`. Dựng lúc 19:00 bằng cài đặt lúc đó.
- Bản MOSS: `thu3p/BAN_THU_XONG_x0.8.mp4`. Dựng bằng cài đặt web hiện tại, chạy lại đúng các lệnh ②③④.

Hai bản dựng ở hai thời điểm khác nhau, nên chữ, che mờ hay phóng có thể khác nhau vì cài đặt đã đổi, không phải vì model nhận diện.

## Số liệu

|                      | Whisper large-v3                      | MOSS 0.9B                             |
|----------------------|---------------------------------------|---------------------------------------|
| Chữ Hán nhận được    | 458                                   | 461                                   |
| Số câu phụ đề        | 37                                    | 46                                    |
| Dấu câu              | Nửa sau gần như mất hết, dòng dồn 4–5 câu | Đoạn nào cũng tách đúng lượt nói        |
| Mốc giờ              | Từng chữ                              | Chỉ theo đoạn (chữ được chia đều)     |
| Thời gian            | (không đo lại)                        | Nhận diện 140 giây, nạp model 94 giây |
| VRAM                 | ~3–4 GB                               | Đỉnh 3,4 GB                           |
| Tách người nói       | Không                                 | Có ([S01], [S02]…)                    |

## Chỗ sai

MOSS đúng, Whisper sai:
- 渴成这样: Whisper ra 咳成
- 仿的还挺像: Whisper ra 放得
- 挂我电话: Whisper ra 管
- 银两银两: Whisper ra 铰两铷两
- 李周周: Whisper ra 李周洲
- 拿不准: Whisper ra chữ phồn thể 拿不準
- 早餐: Whisper ra 早餬
- 怎么跟进了冰柜似的: Whisper mất chữ
- Câu mở đầu "…水,快给我水": Whisper bỏ hẳn

Whisper đúng, MOSS sai:
- 小青,莫失礼: MOSS ra 末世里
- Câu hỏi: MOSS không có dấu ?
- 啦啦啦: có lẽ đúng ra là 辣辣辣. Gemini vẫn dịch đúng thành "Cay quá".
- Một chỗ MOSS cắt đôi câu: "…半夜12点一开门。/ 就通大堂。"

## Cách chạy lại

```
python moss_words.py thu3p/audio_x0.8.wav thu3p/video_thu3p_x0.8_words.json   # nhận diện
python moss_words.py --tu-segments thu3p/video_thu3p_x0.8_words.json          # chỉ dựng lại chữ
python chay_thu3p.py "../output/<tên>/thu3p"                                  # ①②③④
```

`thu3p/lan1_khongcham/` là lần chạy đầu. Lần đó bộ chuyển chưa thêm 。 cuối đoạn, nên phụ đề bị dồn câu.
