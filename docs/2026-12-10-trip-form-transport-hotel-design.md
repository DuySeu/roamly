# Form tạo trip: phương tiện và khách sạn — design

Ngày: 2026-12-10 · Nhánh: `11-update-form-create-trip`

## Mục đích

Hiện plan luôn đưa ra 2–3 phương án đi/về và 2–3 khách sạn, rồi đánh dấu một cái `chosen`. Người dùng thường đã biết mình đi bằng gì, ở đâu (có khi đã đặt vé). Họ muốn một trip **dứt khoát**: đúng 1 phương tiện, đúng 1 khách sạn, và lịch trình xếp quanh khách sạn đó.

Phạm vi:
- Form tạo trip có thêm hai mục **Phương tiện** và **Khách sạn**. Mỗi mục cho chọn giữa "tôi đã có phương án" và "để AI đề xuất", giống cách phần budget đang làm.
- Plan tạo ra có **đúng 1 phương án cho chiều đi, 1 cho chiều về và 1 khách sạn**, không có danh sách so sánh.
- Lịch trình ưu tiên các điểm tham quan gần khách sạn. Mỗi điểm kèm gợi ý cách đi tới.

## Mục tiêu / Không làm / Không được xảy ra

**Mục tiêu**
- Người đã đặt vé nhập loại phương tiện, giờ khởi hành và giá. Plan dùng đúng các giá trị đó.
- Người đã có khách sạn dán tên hoặc địa chỉ, kèm giá/đêm nếu có. Plan dùng đúng khách sạn đó, và các điểm đến được chọn gần nó.
- Khi để AI quyết định, AI chọn 1 phương án mỗi chiều và 1 khách sạn ở khu vực tiện đi tới nhiều điểm tham quan.

**Không làm**
- Không thay đổi các flow chat gợi ý (tìm vé, tìm khách sạn, tư vấn). Các flow đó vẫn gợi ý nhiều phương án như cũ.
- Không dán link Booking/Agoda, không đọc trang khách sạn.
- Không geocode địa chỉ khách sạn, và code không đo khoảng cách. "Gần" là do research theo khu vực cộng với đánh giá của AI.
- Không thêm trường phương tiện/khách sạn vào `RequestDraft` (form mở từ chat). Form mở từ chat mặc định là "để AI đề xuất".

**Không được xảy ra**
- AI hoặc bước cắt budget làm thay đổi giờ, giá hay khách sạn mà người dùng đã nhập khi tạo hoặc re-plan trip. Chỉ khi người dùng tự yêu cầu trong chat thì mới được đổi (xem "Sửa plan qua chat").
- Plan và request lệch nhau, khiến một lần re-plan âm thầm đưa lại lựa chọn cũ.
- Plan tạo từ form có nhiều hơn 1 phương án cho chiều đi/về, hoặc nhiều hơn 1 khách sạn.
- Thêm một lần gọi LLM mới vào đường tạo plan hoặc đường chat (xem CLAUDE.md).

## Ràng buộc

- Request của trip được lưu thành **từng cột** trong `trips` (`sql/migrations/0001_init.sql`), nên cần một migration mới. `jobs.request` (JSONB) chứa request của các lần re-plan, nên request mới phải tự serialize đầy đủ.
- Place search chỉ có tọa độ ở mức thành phố (Open-Meteo, `src/research/places.py`).
- Nguyên tắc của dự án: id, giá và dữ liệu cố định do code đặt, không để model đặt. Mọi output của LLM đều được parse, validate và sửa một lần.
- Plan là JSONB (`trips.plan`). Thêm trường vào `Plan`/`PlanItem` không cần migration, nhưng phải đọc được các plan cũ.

## Các cách đã cân nhắc

1. **Code tự đặt phần người dùng đã chọn, AI chỉ viết phần còn lại.** ← **đã chọn**
   Request mang lựa chọn có cấu trúc. Code tạo `TransportOption`/`Accommodation` từ lựa chọn đó và ghi đè lên bất cứ thứ gì model viết cho những phần này. Bước cắt budget không đụng tới được. Không thêm lần gọi LLM nào.
2. Đưa hết vào prompt, AI chép lại, code kiểm tra có khớp không. Ít code hơn, nhưng AI làm lệch giờ/giá sẽ sinh thêm vòng sửa lỗi, và bước cắt budget có thể "đổi sang vé rẻ hơn".
3. Ghép lựa chọn vào `notes`. Không đổi schema, nhưng không có gì bảo đảm và không kiểm tra được. Loại.

## Những gì người dùng đã quyết định

- Phạm vi "1 phương tiện, 1 khách sạn" là plan tạo từ form. Chat gợi ý vẫn như cũ.
- **Phương tiện**, radio:
  - "Chưa có phương án, để AI đề xuất"
  - "Đã có phương án". Mục này hiện các ô:
    - **Chiều đi**: loại phương tiện, giờ khởi hành (không bắt buộc), giá vé mỗi người (không bắt buộc).
    - **Chiều về**: ô "Giống chiều đi" chép cả loại, giờ và giá. Bỏ tick thì nhập riêng ba ô đó.
    - **Đi lại tại chỗ**: loại phương tiện.
- **Khách sạn**, radio:
  - "Để AI quyết định"
  - "Đã có khách sạn". Mục này hiện một ô text (tên và/hoặc địa chỉ) và ô giá mỗi đêm (không bắt buộc).
- Cách xây: cách 1.
- Sửa qua chat **được phép** đổi vé và khách sạn người dùng đã nhập. Lựa chọn mới được ghi lại vào `trips.transport`/`trips.stay` trong cùng lần lưu plan, để re-plan giữ đúng lựa chọn mới (phương án c).
- Trip đi về trong ngày (`start_date == end_date`) **không có khách sạn**: form ẩn mục Khách sạn, API từ chối `stay`, rule chấp nhận 0 khách sạn.

## Thiết kế

### Domain (`src/domain/trip_request.py`)

Thêm vào `TripRequest`. Giá trị `None` nghĩa là để AI quyết định:

```python
LocalMode = Literal["walk", "motorbike", "car", "bus"]          # car bao gồm taxi/Grab

class LegChoice(BaseModel):            # frozen
    mode: TransportMode                # flight | train | bus | car | motorbike | boat
    depart_time: TimeOfDay | None      # "HH:MM"; ngày lấy từ start_date / end_date
    price_per_person: Money | None     # VND

class TransportChoice(BaseModel):      # frozen
    outbound: LegChoice
    return_: LegChoice = Field(alias="return")
    local_mode: LocalMode

class StayChoice(BaseModel):           # frozen
    text: PlaceText                    # tên và/hoặc địa chỉ, 1–200 ký tự, NFC
    price_per_night: Money | None      # VND, mỗi phòng

TripRequest.transport: TransportChoice | None = None
TripRequest.stay: StayChoice | None = None
```

- `validate_request` báo lỗi khi có `stay` mà `start_date == end_date`.
- Giờ chỉ lưu giờ, không lưu ngày, nên khi chat đổi ngày trip (`update_request`), giờ vẫn giữ nguyên và áp vào ngày mới.
- Giá nhập luôn là **VND**, cùng đơn vị với ô budget.
- Thêm `"walk"` vào `TransportMode` để dùng cho gợi ý di chuyển giữa các điểm. Thêm `"visitor"` vào `PriceBasis`: giá do người dùng nhập, khác với giá ước lượng và giá lấy từ nguồn.

### Database

- Migration mới `sql/migrations/0004_trip_transport_stay.sql`: thêm vào `trips` hai cột `transport jsonb` và `stay jsonb`, cho phép null, có `CHECK (jsonb_typeof(x) = 'object')`. Dạng JSONB vì đây là các object lồng nhau và chỉ dùng khi đọc lại request, không dùng để truy vấn.
- Cập nhật `sql/queries/trips.sql` (insert/select/update request) và repository tương ứng. `jobs.request` tự mang hai trường mới qua `model_dump`.
- Cập nhật `docs/database-schema.drawio`.

### API (`src/api/schemas/trips.py`)

- `CreateTripBody` kế thừa `TripRequest`, nên tự có `transport` và `stay`. `TripOut` trả về hai trường này.
- Cập nhật `docs/api.md`.

### Research (`src/research/queries.py`, `research_service.py`)

- Có `transport`: **bỏ** search `transport` (người dùng đã có vé). Vẫn giữ `local_transport`.
- Có `stay`: **bỏ** search `accommodation`. Query `activities` đổi thành "điểm tham quan gần {stay.text} {place} {styles}" (bản tiếng Anh: "top things to do near {stay.text} {place} {styles}").
- Không có `stay`: các query giữ như cũ.
- Một kind bị bỏ có chủ đích thì **không** tính vào `failed_kinds`, để không sinh cảnh báo `missing_research`.

### Planner (`src/planning/plan_generator.py`, `src/core/prompts.py`)

Vẫn chỉ 1 lần gọi `generate_plan`, cộng 1 lần cắt budget như hiện nay. Không thêm lần gọi nào.

- `<trip>` có thêm phần mô tả lựa chọn. Ví dụ: "transport: fixed by the visitor — outbound flight departs 08:00, 1,500,000 VND/person; return …; getting around: motorbike". Hoặc "transport: choose one". Tương tự cho khách sạn.
- Prompt đổi:
  - Chiều đi/về: **đúng 1** phương án mỗi chiều, `chosen: true`. Khách sạn: **đúng 1**, `chosen: true`, phủ toàn bộ trip.
  - Khi `<trip>` ghi transport/stay là "fixed", model không viết phần đó, chỉ xếp lịch quanh nó.
  - Khi để AI chọn khách sạn: chọn ở khu vực thuận tiện đi tới nhiều điểm tham quan trong sources.
  - Điểm đến: ưu tiên điểm tham quan gần khách sạn. Điểm xa chỉ dùng khi nó đáng đi, và gom các điểm xa vào cùng một ngày.
  - Mỗi item không phải `transport` và không ở khách sạn có `transport_mode` (cách đi tới từ điểm trước đó) và `getting_there` (xem dưới). Khi có `local_mode`, dùng phương tiện đó, trừ trường hợp đi bộ hợp lý hơn.
- `_assemble`: khi có `transport`, code **thay** `transport_options` chiều đi/về bằng hai `TransportOption` tạo từ `LegChoice`: `chosen=True`, `depart = ngày + depart_time`, `price_basis="visitor"` nếu có giá, `"estimate"` với giá 0 nếu không có. `summary` do code ghép, ví dụ "Máy bay Hà Nội → Nha Trang". Tương tự, khi có `local_mode`, code tạo một option `local`. Khi có `stay`, code thay `accommodation` bằng một `Accommodation`: `name = stay.text`, `check_in/check_out` là ngày trip, `rooms = ceil(travelers / 2)`, giá như trên.
  Nếu người dùng không nhập giá thì giá là ước lượng. Gợi ý cho builder: cho model viết giá ước lượng vào phần tương ứng của nó, rồi code lấy giá đó thay vì để 0. Xem "Còn lại cho builder".
- Bước cắt budget: vì code ghi đè các phần cố định ở cả hai lần, bước cắt không đổi được chúng. Prompt cắt ghi rõ phần nào cố định, để model cắt ở chỗ khác.

### Model plan (`src/domain/plan.py`)

- `PlanItem.getting_there: str | None` (tối đa ~120 ký tự). Ví dụ: "Xe máy 10 phút từ khách sạn, gửi xe 5.000đ". Đây là thông tin, không cộng vào tổng chi phí. Chi phí đi lại tại chỗ đáng kể (thuê xe cả ngày, vé tàu) vẫn là item `transport` riêng như hiện nay.
- Plan cũ không có trường này vẫn đọc được, vì giá trị mặc định là `None`.

### Rules (`src/domain/plan_rules.py`)

`check_plan` chạy cả khi tạo plan lẫn sau mỗi lần sửa qua chat (`planning/plan_editor.py:130`, `orchestration/flows/edit_plan.py:96`). Vì vậy các rule đếm số lượng tách làm hai mức:

- **Chỉ khi tạo hoặc re-plan** (`generate_plan` truyền cờ, ví dụ `strict_counts=True`):
  - Chiều đi/về: đúng 1 option và option đó `chosen` (trước đây là 2–3 option).
  - Khách sạn: đúng 1 và `chosen`. Riêng trip trong ngày: 0 khách sạn.
  - Local: 0 hoặc 1 option.
- **Mọi lúc**, kể cả khi sửa qua chat: giữ các rule như hiện nay (mỗi chiều 1 `chosen`, tối đa 1 khách sạn `chosen`). Nhờ vậy các plan cũ có 2–3 option vẫn sửa được.
- Không có rule "phần cố định phải khớp với request". Lúc tạo plan, code đã ghi đè các phần này. Lúc sửa qua chat, request được cập nhật theo plan (xem dưới).

### Sửa plan qua chat (`src/domain/plan_edit.py`)

Để trip luôn giữ đúng 1:
- `add_transport_option`: phương án mới **thay** phương án hiện tại của chiều đó, luôn ở trạng thái chosen, và item tương ứng trong lịch được đổi theo. Trường `choose` bị bỏ qua, hoặc bỏ khỏi schema.
- `set_accommodation` với khách sạn mới: thay khách sạn hiện tại.
- `choose_transport_option`: chỉ còn ý nghĩa với plan cũ có nhiều option. Vẫn giữ để plan cũ chạy được.
- **Ghi lại vào request.** Khi trip có `transport` hoặc `stay`, mà một lần sửa đổi phương án đi/về hay khách sạn (`add_transport_option`, `choose_transport_option`, `set_accommodation`, hoặc `update_item` trên item transport gắn với option, đổi giờ/giá/mode), code tính lại `TransportChoice`/`StayChoice` từ plan mới. Giá trị mới được ghi vào `trips.transport`/`trips.stay` trong **cùng transaction** với lần ghi plan, cùng điều kiện `plan_revision`.
  Quy tắc tính lại: `LegChoice` lấy từ option `chosen` của chiều đó (mode, giờ trong `depart`, giá nếu `price_basis` là `visitor` hoặc `source`). `StayChoice` lấy từ khách sạn `chosen` (`text = name`, có `area` thì ghép thêm). Đổi `local` thì cập nhật `local_mode`.
  Trip để AI quyết định (`transport`/`stay` là null) thì vẫn để null. Không thêm lần gọi LLM nào.
- Phần ghi này nằm trong repository/service. `apply_edit` chỉ trả về request mới tính được (ví dụ trường `choice_changes` trong `EditResult`), không chạy SQL.
- Cập nhật `docs/chat-intents.md` và `docs/api.md` (nếu `TripOut` sau khi sửa trả về request mới) theo hành vi này.

### Frontend

- `TripFormValues`: thêm `transport_auto: boolean`, `outbound {mode, depart_time, price}`, `return_same: boolean`, `return {…}`, `local_mode`, `stay_auto: boolean`, `stay_text`, `stay_price`. Mặc định cả hai mục là "để AI".
- `TripForm.tsx`: hai fieldset radio theo mẫu budget đang có. Ô giá dùng cách hiển thị số giống ô budget.

  ```
  Phương tiện
  (•) Chưa có phương án, để AI đề xuất   ( ) Đã có phương án
      Chiều đi:   [Máy bay ▾]  [08:00]  [1.500.000] đ/người
      Chiều về:   [x] Giống chiều đi
      Tại chỗ:    [Xe máy ▾]
  Khách sạn
  (•) Để AI quyết định   ( ) Đã có khách sạn
      [Mường Thanh Luxury, 60 Trần Phú, Nha Trang     ]  [800.000] đ/đêm
  ```
- Khi ngày đi bằng ngày về: ẩn mục Khách sạn và không gửi `stay`.
- `validateTripForm`: khi chọn "Đã có khách sạn" thì `stay_text` bắt buộc, tối đa 200 ký tự. Giá phải lớn hơn 0 nếu có nhập. `toCreateTripBody` gửi `null` khi chọn AI.
- `PlanView`/`TransportOptions`: hiển thị 1 thẻ mỗi chiều, 1 khách sạn. Hiện `getting_there` dưới mỗi item. Hiển thị nhãn cho giá `visitor` ("giá bạn nhập").
- i18n: `en.json`, `vi.json`. Cập nhật mocks/fixtures và test.

### Excel export

`utils/xlsx_exporter.py` đọc `price_basis` và `transport_mode`. Cần xử lý hai giá trị mới `visitor` và `walk`. Cân nhắc thêm `getting_there` vào cột ghi chú.

### Docs cần cập nhật

`docs/api.md`, `docs/database-schema.drawio`, `docs/chat-intents.md` (các thao tác sửa transport/stay), `docs/intent-flow.html` (bước research/plan, nếu trang này mô tả chúng).

## Các quyết định của mình (người dùng chưa xác nhận)

- Giá nhập bằng VND. Giờ chỉ là "HH:MM". Thêm `price_basis="visitor"` và `TransportMode` có thêm `"walk"`.
- `rooms = ceil(travelers / 2)` cho khách sạn tự nhập, giống `booking_links`.
- Có `transport` thì bỏ search `transport`. Có `stay` thì bỏ search `accommodation` và đổi query `activities` sang "gần khách sạn".
- `getting_there` chỉ là thông tin, không cộng vào chi phí.
- Sửa qua chat thì thay thế chứ không thêm phương án. Form mở từ chat mặc định là "để AI".
- Rule đếm "đúng 1" chỉ áp dụng khi tạo/re-plan. Khi sửa qua chat vẫn dùng rule cũ, để plan cũ không bị khóa.
- Ghi lại vào request chỉ áp dụng với trip đã có lựa chọn cố định. Trip để AI quyết định vẫn để null.

## Còn lại cho builder

- Giá ước lượng khi người dùng không nhập giá: lấy từ phần model viết, hoặc để 0 với `estimate`.
- Cách viết `summary` cho option và hai ngôn ngữ của nó.
- Chi tiết đặt tên trường frontend, bố cục responsive và cách hiển thị icon `walk`.
