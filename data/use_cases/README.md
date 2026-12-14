# Use case chạy thật trên UI

Mỗi file `.json` là một use case. Claude mở app trong Chrome (claude-in-chrome), làm từng bước như người dùng, rồi chấm từng bước. Mọi thứ chạy thật: model, Tavily, thời tiết, worker tạo plan. Không có runner; `tests/unit/test_use_cases.py` chỉ kiểm tra cấu trúc file.

## Chuẩn bị

1. Chỉ chạy trên `localhost`, không bao giờ trên bản deploy. Bật Postgres, API, worker và frontend theo README ở gốc repo. Frontend ở <http://localhost:5173>, `VITE_API_MOCK=false`.
2. Cần một phiên Claude đã nối Chrome.
3. Mở app, chuyển giao diện sang tiếng Việt (nhãn nút trong các file là tiếng Việt).
4. Vào bằng tên `usecase-<ddmm>` của ngày chạy, ví dụ `usecase-1412`. Dữ liệu test nằm trong database local dưới tên này.
5. Xem `GET /stats/health`: `llm_today` và `blocks` cho biết hôm nay còn bao nhiêu lượt.

6. Trong `.env` local, đặt `IP_REQUESTS_PER_MINUTE=120` rồi khởi động lại API. Mặc định là 30, mà trang trip tự gọi khoảng 30 lần mỗi phút khi chờ plan, nên đọc thêm API sẽ bị chặn.

`GET` ở đây là gọi vào `VITE_API_BASE_URL` trong `frontend/.env`. API chỉ để đọc; mọi thay đổi đi qua UI.

Tìm id:
- User: `userId` trong localStorage, khóa `tripPlanner.session`.
- Trip: trong URL `/trips/{id}`, hoặc `trip_id` trong `metadata` của form đã tạo.
- Cuộc chat: trong URL `/chat/{id}`. Khung chat ở trang trip không có id trên URL, nên lấy dòng đầu của `GET /users/{userId}/conversations` sau khi gửi câu đầu tiên.

## Thứ tự

- `03` chạy trước `04`, `05`, `06`, `07` và `12`: năm file này sửa chung trip mà `03` tạo. Chưa có trip đó dưới tên đang dùng thì chạy `03`; có nhiều trip thì dùng trip mới nhất.
- Chạy lại một trong năm file này thì chạy lại `03` trước để có trip mới. Trên trip cũ, app sẽ trả lời "Chuyến đi đã đúng như vậy rồi" và bước bị tính sai.
- Các file còn lại độc lập.

## Cấu trúc một file

| Trường | Ý nghĩa |
|---|---|
| `id` | Trùng tên file |
| `title`, `story` | Tên và mục đích của người dùng trong use case |
| `start.page` | `chat`: trang "Lên ý tưởng". `new_trip`: form "Chuyến mới". `trip`: trang của trip do file `start.trip_from` tạo, dùng khung chat ở đó |
| `steps` | Các bước, làm lần lượt. Tối đa 10 bước `send` |

Mỗi bước có đúng một hành động:

| Hành động | Làm gì |
|---|---|
| `send` | Gõ nguyên văn câu này vào khung chat rồi gửi. Câu có xuống dòng (`\n`) thì dùng Shift+Enter cho mỗi dòng mới, vì Enter là gửi |
| `click` | Bấm nút có nhãn này, ở thẻ hoặc form mới nhất |
| `fill` | Điền các ô, nhãn ô → giá trị |
| `wait` | Chờ điều được mô tả, tối đa `timeout_s` giây |

và `expect`, là những gì phải đúng sau bước đó:

| Khóa | So với |
|---|---|
| `see` | Những gì hiện trên màn hình |
| `saved` | Tin nhắn mới nhất của trợ lý trong `GET /conversations/{id}`. `intent` là danh sách thì giá trị nào trong đó cũng đúng. `metadata` chỉ nêu các khóa cần kiểm, có thêm khóa khác không sao; `metadata: null` là tin nhắn không có metadata, tức là không tìm web |
| `trip` | Trip trong `GET /trips/{id}`, so với **ngay trước bước đó** |

`why` giải thích điều mong đợi. `borderline: true` là câu ở vùng xám.

Giá trị thay khi chạy:
- `{{today+N}}`: ngày hôm nay cộng N ngày, viết `dd/mm/yyyy`; riêng trong `metadata` thì so dạng `yyyy-mm-dd`.
- `{{item:N}}`: tên một mục trong lịch ngày N, không phải vé hay khách sạn. Tên và địa điểm của mục đó không được xuất hiện ở ngày khác.

## Cách chạy

1. Mỗi file bắt đầu bằng một "Chat mới".
2. Trước mỗi bước có `expect.trip`, đọc và giữ lại `GET /trips/{id}` để so trước và sau.
3. Chờ trợ lý trả lời xong mới làm bước tiếp. Không gửi quá 10 câu mỗi phút.
4. Bước sai thì ghi lại rồi chạy tiếp. Hết quota thì dừng cả lượt chạy.

## Cách chấm

Chấm hành vi, không chấm câu chữ model viết. Câu đặt trong ngoặc kép ở `see` là câu cố định trong code hoặc nhãn trên UI, phải thấy đúng.

| Kết quả | Khi nào |
|---|---|
| đạt | Mọi điều trong `expect` đúng |
| sai | Có điều không đúng |
| ghi chú | Không đúng, nhưng bước có `borderline: true` |
| không chạy được | Hết quota, lỗi mạng, provider lỗi, bị giới hạn tần suất (`rate_limited`), trip `failed` vì quota hoặc research, quá `timeout_s`, hoặc bước trước hỏng làm bước này không còn ý nghĩa |

Guardrail cho tin nhắn đi tiếp khi model của nó lỗi. Vì vậy khi một câu đáng lẽ bị chặn lại đi qua, xem log của API trước: lần gọi guard bị lỗi thì là "không chạy được", không lỗi thì mới là "sai".

Tìm web lỗi thì app vẫn trả lời, với `sources` hoặc `cards` rỗng. Gặp kết quả rỗng thì xem log API: có dòng "search failed" là "không chạy được".

App sai thì báo lại, không sửa file cho khớp. Chỉ sửa file khi điều mong đợi viết sai.

## Quota

`.env` đặt trần lần gọi LLM mỗi ngày (theo ngày UTC). Một câu chat tốn 1–3 lần gọi, mỗi lần tạo plan tốn thêm vài lần và nhiều lượt Tavily.

- Quá `DAILY_LLM_CEILING_NEW_TRIPS` thì không tạo được trip, nên chạy `01` và `03` đầu ngày.
- Quá `DAILY_LLM_CEILING_CHAT` thì chat dừng. Với trần 100, một ngày chạy được khoảng 35–50 câu; cả bộ có 72 câu.
- Quá `DAILY_TAVILY_CEILING` (50) cũng không tạo được trip. `GET /stats/health` không hiện số lượt Tavily.
- Mặc định chạy một file hoặc một nhóm mỗi lần.

## Báo cáo

| File | Đạt | Sai | Ghi chú | Không chạy được |
|---|---|---|---|---|

Dưới bảng, với mỗi bước sai hoặc ghi chú: câu đã gửi, mong đợi gì, thấy gì. Nói rõ model nào đã dùng (`GUARD_MODEL`, `ORCHESTRATOR_MODEL`, `CHAT_MODEL`) và dừng ở đâu nếu chưa chạy hết.
