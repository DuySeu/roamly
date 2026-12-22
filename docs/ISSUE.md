# Lỗi còn mở của use case 05 (sửa lịch từng ngày)

Cập nhật 22/12/2026. Kịch bản: `data/use_cases/05-edit-itinerary-days.json`.

ISSUE-2, ISSUE-3 và ISSUE-4 đã sửa theo [kế hoạch](2026-12-16-edit-plan-fixes-plan.md), kiểm lại trên app local ngày 22/12 không còn tái hiện, nên được bỏ khỏi file này.

| Lỗi | Mô tả | Thực trạng |
|---|---|---|
| ISSUE-1 | "đổi plan ngày 2 nhẹ nhàng hơn" bị từ chối | Chưa sửa, chưa rõ nguyên nhân, chưa chạy lại |
| ISSUE-5 | Yêu cầu hợp lệ bị từ chối vì model free trả về rỗng | Chưa sửa, đã tái hiện |
| ISSUE-6 | Bảo "thêm" mục đã có thì model đánh dấu nó là hoàn tất | Chưa sửa, gặp 1 lần |

## ISSUE-1: "đổi plan ngày 2 nhẹ nhàng hơn" bị từ chối

- **Hiện tượng:** (trên `ai-trip-api.fly.dev`, trip Phú Quốc 3 ngày) chat đứng ở "Editing the plan" hơn 1 phút, rồi trả lời "Mình chưa thể biến yêu cầu đó thành một thay đổi hợp lệ". Lịch không đổi.
- **Mong đợi:** ngày 2 nhẹ hơn, các ngày khác giữ nguyên.
- **Thực trạng:** chưa sửa. Chưa chạy lại trên app local và chưa xem log `fly.dev`.
- **Nguyên nhân:** chưa xác định. Câu trả lời là hằng `CANNOT_APPLY`, phát ra ở hai chỗ trong [edit_plan.py](../src/orchestration/flows/edit_plan.py):
  - [dòng 248](../src/orchestration/flows/edit_plan.py#L248): `propose_edit` lỗi sau một lần sửa (`InvalidLLMOutput` hoặc `EditRejected`);
  - [dòng 272](../src/orchestration/flows/edit_plan.py#L272): kế hoạch đã sửa vi phạm `check_plan`.
- **Nghi vấn (chưa kiểm chứng):**
  - Cùng nguyên nhân với ISSUE-5, vì triệu chứng giống nhau.
  - Hoặc model viết lại cả ngày (`replace_day`) rồi xếp giờ sai thứ tự, nên bị `check_plan` từ chối. Ngày 2 của trip đó có mục xe 09:00–18:00 chồng lên các mục khác.
- **Cần làm:** lấy `fly logs`, tìm dòng `itinerary edit failed` hoặc `edited plan breaks rules`.

## ISSUE-5: yêu cầu hợp lệ bị từ chối vì model free trả về rỗng

- **Hiện tượng:** chat trả lời "Mình chưa thể biến yêu cầu đó thành một thay đổi hợp lệ" cho yêu cầu bình thường như "thêm kem chống nắng vào danh sách chuẩn bị". Lịch không đổi. Ngày 22/12 trên app local bị 4 lần: 1 lần ở bước thêm quán cà phê, 3 lần ở bước kem chống nắng.
- **Mong đợi:** yêu cầu được thực hiện.
- **Thực trạng:** chưa sửa. `.env` local vẫn để `CHAT_MODEL=openrouter/free`. Chưa kiểm cấu hình trên `fly.dev`.
- **Nguyên nhân (đã tái hiện):** `openrouter/free` chọn model free ngẫu nhiên. Gọi lại yêu cầu kem chống nắng 4 lượt:
  - 3 lượt trúng `nvidia/nemotron-3.5-super-vl:free`, trả JSON hợp lệ (1540–2254 output token);
  - 1 lượt trúng `liquid/lfm-3-1.7b:free`, dùng hết 8192 token cho phần suy luận, nội dung rỗng, `finish_reason=length`. Lần gọi sửa lỗi của lượt này trúng Nemotron nên thành công.
  - Nếu lần gọi sửa lỗi cũng trúng model trả rỗng thì người dùng nhận câu từ chối.
- **Phần chưa chắc:**
  - 3 lần từ chối ở bước kem chống nắng có cả hai lần gọi đúng 8192 token, khớp kiểu lỗi này, nhưng không chứng minh được đã trúng model nào.
  - Lần từ chối ở bước cà phê có lượt đầu 8153 token, có thể còn lý do khác.
- **Vì sao khó phát hiện:**
  - `llm_calls` ghi `outcome=ok` cho cả lần trả rỗng, không lưu model thật và `finish_reason`.
  - `MAX_OUTPUT_TOKENS` chỉ gửi cho Bedrock ([wiring.py:34](../src/core/wiring.py#L34)), không gửi cho OpenRouter.
- **Hướng sửa:**
  - Tạm thời: đặt `CHAT_MODEL=nvidia/nemotron-3.5-super-vl:free`. Đổi lại, không còn model khác thay khi model này bị giới hạn lượt gọi.
  - Lâu dài: coi câu trả lời rỗng hoặc bị cắt là lỗi của model và gọi lại từ đầu ([model_router.py:394](../src/models/model_router.py#L394)); ghi model thật và `finish_reason` vào `llm_calls`.

## ISSUE-6: bảo "thêm" mục đã có thì model đánh dấu nó là hoàn tất

- **Hiện tượng:** danh sách chuẩn bị đã có "Bring sunscreen" (chưa đánh dấu). Gửi lại "thêm kem chống nắng vào danh sách chuẩn bị", app trả lời "Đã đánh dấu mục kem chống nắng là hoàn tất", hiện "Đã đổi: Cập nhật danh sách chuẩn bị (7 mục)" và `plan_revision` tăng từ 4 lên 5.
- **Mong đợi:** không đổi gì, báo là mục đã có.
- **Thực trạng:** chưa sửa. Gặp 1 lần với `nvidia/nemotron-3.5-super-vl:free`. Lần gửi tiếp theo (mục đã ở trạng thái hoàn tất) app trả lời đúng là không đổi gì.
- **Nguyên nhân:** model tự đổi `done` thành `true` trong `update_checklist`. Thay đổi là có thật nên app báo "Đã đổi" đúng với dữ liệu. Prompt (`plan_editor_prompt`) không nói gì về việc giữ nguyên `done`.
- **Hướng sửa:** thêm quy tắc prompt chỉ đổi `done` khi người dùng yêu cầu; nếu cần chặt hơn thì kiểm tra trong `apply_edit`.
