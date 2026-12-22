# Sửa các lỗi của luồng edit_plan (ISSUE-1 đến ISSUE-4)

Bản thiết kế ngắn cho các lỗi ghi trong `docs/ISSUE.md`, phát hiện khi test use case 05 trên trip Phú Quốc.

## Mục đích

Khi khách chat để sửa lịch, app phải đổi đúng thứ khách nói, đặt mục mới đúng giờ, và báo đúng việc đã làm. Nếu phải dời mục cũ để nhường chỗ thì được, nhưng phải nói rõ.

## Mục tiêu

- Mục mới thêm vào luôn có giờ và hiện đúng vị trí trên UI (ISSUE-2).
- Mục cũ không được nhắc tới chỉ được dời giờ để nhường chỗ, không được đổi gì khác, và mỗi lần dời có một dòng báo "Dời giờ X: cũ → mới" (ISSUE-3, quyết định của bạn).
- Một yêu cầu không đổi được gì thì không báo "Đã đổi", không tăng `plan_revision` (ISSUE-4).
- Câu trả lời không lộ id nội bộ như `ck_6` hay `it_3` (ISSUE-4).
- Tìm ra nguyên nhân thật của ISSUE-1 trước khi sửa.

## Không làm

- Không thêm lệnh gọi LLM nào (theo CLAUDE.md, việc này cần bạn duyệt).
- Không sửa cơ chế tải lại plan trên UI: `useChatStream.ts` đã làm mới trip khi nhận sự kiện `plan` và khi trả lời xong.
- Không đổi schema database.

## Phản mục tiêu

- Chặn quá chặt làm app từ chối nhiều yêu cầu hợp lệ hơn hiện nay. ISSUE-1 cho thấy từ chối là trải nghiệm tệ nhất.
- Dời giờ mục cũ mà không báo cho khách.

## Các cách đã cân nhắc (cho ISSUE-3)

1. **Model gắn nhãn từng lệnh, code kiểm tra (đã chọn).** `update_item` có thêm trường `reason`: `"asked"` hoặc `"make_room"`. Lệnh `make_room` chỉ được đổi giờ, và code từ chối nếu đổi thứ khác. Điểm yếu: model có thể gắn sai nhãn `asked`, nhưng dòng báo vẫn hiện tên mục đó.
2. **Code suy ra từ các trường bị đổi, không chặn.** Rẻ nhất, nhưng nếu model đổi tên mục cũ thì vẫn lọt.
3. **Code đối chiếu tên mục với tin nhắn.** Dễ vỡ: "ngày 2 nhẹ nhàng hơn" không nhắc mục nào, nên sẽ chặn sai đúng loại yêu cầu ở ISSUE-1.

Bạn chọn cách 1 vì nó có chặn bằng code mà không làm tăng số lần từ chối.

## Thiết kế

### ISSUE-3: dời giờ để nhường chỗ

- `UpdateItem` trong `src/domain/plan_edit.py` có thêm `reason: Literal["asked", "make_room"] = "asked"`. Trường này tự hiện trong schema mà model thấy, qua `compact_schema`.
- `apply_op`: một lệnh `make_room` đổi trường nào ngoài `start_time` và `end_time` thì ném `EditRejected` với câu cho model sửa, ví dụ `update_item: it_5 only moves to make room, change nothing but its times`. Vòng sửa lỗi sẵn có trong `call_json` lo phần còn lại.
- Thêm loại `ChangeKind` mới là `"retime_item"`. `Change` có thêm giờ bắt đầu cũ và mới. **Theo tôi chọn:** mọi `update_item` chỉ đổi giờ đều báo bằng dòng này, dù nhãn là `asked` hay `make_room`, vì cách báo đó rõ hơn "Cập nhật X".
- `edit_replies.py`: dòng mới `("Moved {title}: {old_time} → {new_time}", "Dời giờ {title}: {old_time} → {new_time}")`.
- `plan_editor_prompt` có thêm quy tắc: giữ nguyên các mục khách không nhắc; nếu mục mới hoặc mục được sửa chồng giờ lên mục khác, được dời giờ mục đó với `reason: "make_room"` và không đổi gì khác của nó.

### ISSUE-2: mục mới phải có giờ

- `apply_op` với `AddItem`: nếu `item.start_time` rỗng thì ném `EditRejected("add_item: give the new item a start_time")`. Chỉ áp cho `add_item`. Mục không giờ vẫn hợp lệ ở chỗ khác, ví dụ vé chiều đi trong `_replace_day`.
- Prompt: mục mới phải có `start_time` và `end_time` trong khung khách nói (sáng, chiều, tối), và theo thứ tự giờ.
- Frontend `PlanView.tsx:198`: bỏ `toSorted`, hiển thị đúng thứ tự backend trả về. Backend đã giữ thứ tự: `insert_sorted`, `_replace_day`, và `check_plan` kiểm thứ tự các mục có giờ.

### ISSUE-4: không đổi thì không báo đổi, không lộ id

- `apply_edit`: so plan trước và sau mỗi lệnh. Lệnh không làm plan khác đi thì không tạo `Change`. **Theo tôi chọn:** với checklist, so theo nội dung (label, category, giá, done) và bỏ qua id, vì model có thể ghi lại cùng các mục mà không kèm id.
- `edit_plan.py`: nếu `result.changed` rỗng thì không thêm `"set_trip_days"` vào `queries`. Luồng sẽ rơi về nhánh `NOTHING_CHANGED` sẵn có, không lưu và không tăng `plan_revision`. **Theo tôi chọn:** nhánh này hiện thêm `explanation` của model nếu có, để khách biết vì sao không đổi (ví dụ "kem chống nắng đã có trong danh sách").
- Lọc id khỏi `explanation` bằng code trước khi hiện. Các id có dạng `it_N`, `ck_N`, `tr_N`, `ac_N` (các tiền tố `next_id` dùng). **Theo tôi chọn:** id nào có trong plan thì thay bằng tên hoặc nhãn của mục đó, id không rõ thì bỏ đi. Prompt cũng có thêm quy tắc không nhắc id trong `explanation`.

### ISSUE-1: chẩn đoán trước

- Đọc bảng `llm_calls` của tin nhắn đó (lọc theo `message_id`, xem `outcome` và `error`), hoặc `fly logs` tìm dòng `itinerary edit failed` hay `edited plan breaks rules`. Bước này cần bạn cấp quyền truy cập hoặc gửi log.
- Cách sửa quyết định sau khi biết nguyên nhân. Thay đổi ở ISSUE-3 (cho dời giờ có nhãn) có thể đã gỡ được trường hợp chồng giờ.

## Kiểm thử

- Unit test trong `tests/unit`:
  - `apply_edit` từ chối `make_room` đổi tên; chấp nhận `make_room` chỉ đổi giờ; từ chối `add_item` không giờ.
  - Lệnh không có tác dụng thì không tạo `Change`; checklist ghi lại y hệt thì không đổi.
  - Lọc id khỏi `explanation`.
  - Có dòng "Dời giờ" trong `edit_reply`.
- Test flow `edit_plan`: checklist không đổi thì không gọi `save_edit`.
- Frontend: test `PlanView` giữ thứ tự backend gửi, kể cả mục không giờ.
- Chạy lại use case 05 trên trip mới khi hạn mức AI đã được đặt lại.

## Tài liệu cần sửa cùng

- `docs/chat-intents.md`: các bước của edit_plan và số dòng `file:line` trích dẫn, kiểm lại sau khi sửa `edit_plan.py`.
- `docs/intent-flow.html`: `STEPS` của edit_plan nếu có mô tả nhánh không đổi gì.
- `docs/ISSUE.md`: đánh dấu đã sửa sau khi xong.

## Để lại cho người làm

Tên chính xác của các trường mới trên `Change`, câu chữ tiếng Anh của prompt, và cách so checklist theo nội dung.
