# Intent của tin nhắn chat

Mỗi tin nhắn của người dùng được orchestrator (`OrchestratorAgent`) đọc cùng 10 tin nhắn gần nhất, rồi chọn một trong 7 flow của `CATALOG` (`src/orchestration/task_planner.py:28`). Flow được chọn quyết định intent của câu trả lời (`FLOW_INTENT`, `src/orchestration/task_planner.py:85`), và intent đó được lưu ở `messages.intent`; phần có cấu trúc của câu trả lời nằm ở `messages.metadata` (bảng ở `docs/api.md`, mục `GET /conversations/{conversation_id}`). Nhiều flow có thể chung một intent: flow quyết định chạy gì, intent quyết định frontend hiển thị gì. Mô tả của từng flow trong `CATALOG` là thứ duy nhất orchestrator dựa vào để chọn, nên muốn đổi cách phân loại thì sửa mô tả đó. Tên gọi flow, agent, purpose và biến model ở `docs/naming.md`.

## Params orchestrator trả cho từng flow

Trong cùng một lần gọi, orchestrator trả thêm `params` cho step nó chọn, theo model params của flow đó (`AgentSpec.params`; các model nằm trong file của flow ở `src/orchestration/flows/`). Orchestrator nhận thêm `<today>` và `<draft>` (`request_draft` của cuộc chat) để điền params từ cả cuộc chat: chỉ điều người dùng đã nói, `<draft>` thắng câu chat cũ trừ khi tin nhắn mới đổi giá trị đó. Prompt liệt kê params của mỗi agent, sinh từ các model (`describe_params`, `src/orchestration/routing_schema.py`). Mọi trường đều có thể bỏ trống; trường sai kiểu hoặc không thuộc flow bị bỏ và ghi log, không bao giờ khiến orchestrator phải sửa lại hay rơi về fallback (`check_semantics`). Flow nào không nhận được trường cần thiết thì lấy từ trip đang mở, `request_draft` hoặc mặc định như trước. Mỗi tin nhắn chỉ luôn có hai lần gọi LLM (guardrail, orchestrator); flow thêm nhiều nhất một lần để viết câu trả lời.

| Flow | Model | Params |
|---|---|---|
| `normal_answer`, `advice`, `edit_plan` | `NoParams` | không có (`advice` vẫn dùng `step.task` làm câu tìm web) |
| `discover` | `DiscoverParams` | `origin`, `start_date`, `end_date`, `month`, `length_days`, `travelers`, `travel_styles`, `budget_amount`, `budget_scope` |
| `create_trip` | `CreateTripParams` | các trường của `discover` cộng `destination_name`, `language`, `notes` |
| `hotel_search` | `HotelParams` | `place`, `check_in`, `check_out` |
| `flight_search` | `FlightParams` | `origin`, `destination`, `depart`, `return`, `trip_type` (`one_way` chỉ khi người dùng nói "một chiều", `round_trip` khi nói "khứ hồi") |

## Câu hỏi nào ra intent nào

| Intent | Flow | Câu hỏi có nội dung như thế nào | Ví dụ | Chỉ có trong |
|---|---|---|---|---|
| `advice` | `normal_answer` | Chào hỏi, cảm ơn, tạm biệt, trò chuyện, hỏi app làm được gì; câu hỏi về plan của trip đang mở mà plan đã trả lời được. Không tìm web; có plan thì trả lời từ plan (`NormalAnswerAgent.about_plan`), không có thì `NormalAnswerAgent.general`. `metadata = null` | "xin chào", "Ngày 2 đi những đâu?", "Tổng chi phí bao nhiêu?" | Cả hai |
| `advice` | `advice` | Mọi câu hỏi du lịch còn lại: mẹo chung, thông tin về một địa điểm (ở khu nào, xem gì, đi lại, lễ hội, visa), lời khuyên cho chuyến đi đã có điểm đến, câu hỏi về một nơi trong plan mà plan không trả lời được. **Luôn tìm web** với câu query orchestrator viết trong `step.task` (không có kết quả thì tìm lại với thêm "travel guide"), rồi `AdviceAgent` trả lời. Câu trả lời trích nguồn bằng `[n]`; `metadata = {"searched": true, "sources": [{"n", "title", "url"}]}`, nguồn đánh số từ 1 theo thứ tự đã lưu, chỉ nguồn có url http(s) (`cited_sources`, `src/orchestration/flows/advice.py`). Search lỗi hoặc hết quota thì vẫn trả lời, `sources = []` | "Đi biển nên mang gì?", "Tôi muốn đi Hải Phòng 3 ngày, nên ở khu nào?", "Tháng 7 Đà Nẵng có lễ hội gì?" | Cả hai |
| `discover` | `discover` | Muốn ý tưởng đi đâu, hoặc muốn đi chơi mà chưa có điểm đến. Params ghép vào draft (không gọi LLM để đọc chat); draft còn thiếu thì mở thẻ hỏi nhu cầu 6 bước, đủ rồi thì gợi ý điểm đến (`DestinationSuggestAgent`, lần gọi LLM duy nhất của flow) | "Tôi muốn đi du lịch biển", "gợi ý chỗ đi chơi cuối tuần" | Cả hai |
| `booking_search` | `hotel_search` | Tìm khách sạn ở một nơi đã nêu tên, hoặc giá mỗi đêm | "Khách sạn 4 sao ở Đà Nẵng giá bao nhiêu một đêm?" | Cả hai |
| `booking_search` | `flight_search` | Tìm vé máy bay, tàu, xe giữa hai nơi, hoặc giá vé | "vé máy bay Hà Nội đi Đà Nẵng" | Cả hai |
| `create_trip` | `create_trip` | Nhờ thẳng app lên plan cho một trip mới ngay bây giờ, hoặc trả lời "có", "ok", "yes" ngay sau khi assistant hỏi có muốn lên plan không. Form điền sẵn từ params và draft, tọa độ điểm đến lấy từ tìm địa điểm theo `destination_name`; không gọi LLM sau orchestrator | "Tạo plan trip Đà Lạt 3 ngày cho 2 người đi từ Hà Nội cho tôi" | Cả hai, trừ khi muốn sửa trip đang mở |
| `edit_plan` | `edit_plan` | Sửa plan của trip đang mở: thêm, dời, thay, bỏ, đổi ngày, số người, nơi đi, ngôn ngữ | "Đổi ngày 2 sang đi Cát Bà" | Chat của trip |

## Tin nhắn không qua orchestrator

| Khi nào | Chạy gì |
|---|---|
| Tin nhắn gõ tay bị guardrail chặn (`GUARDRAIL_CONFIG` trong `src/orchestration/guard.py`, prompt và denylist ở `src/guardrail/prompt/*.txt`: `denylist`, rồi `travel_only` chấm `off_topic`, `prompt_injection`, `harmful` từ 0.7) | Trả câu cố định `OFF_TOPIC` (`src/orchestration/guard.py`), lưu `advice` với `{"blocked": true, "guard": ..., "category": ...}`. Guard chạy trước orchestrator (`src/orchestration/orchestrator.py`, `_dispatch`); guard lỗi thì tin nhắn đi tiếp. Bấm thẻ không qua guard |
| `POST /chat` có `discover_message_id` | Đóng thẻ hỏi nhu cầu, gợi ý điểm đến từ draft hiện có. Lưu `discover` với `{"kind": "suggestions"}` |
| `POST /chat` có `booking_message_id` và `dates` | Đóng thẻ chờ ngày, tìm khách sạn hoặc vé với ngày đã chọn. Lưu `booking_search` với `status = results` |
| `PATCH /conversations/{id}/messages/{message_id}` trả lời một bước | Ghi câu trả lời vào thẻ và draft, không gọi AI |
| Bấm Create trên form | `POST /trips` với `message_id` đặt `metadata.status` của form từ `open` thành `created` kèm `trip_id` (`src/api/routes/trips.py`) |
| Bấm Cancel trên form | `PATCH` với `{"status": "canceled"}` đặt `metadata.status` thành `canceled` |

## Các bước báo lên UI

Trong lúc trả lời, stream gửi event `progress` ngay trước mỗi bước (`progress_event`, `src/orchestration/events.py`); frontend hiện danh sách bước thay cho "Đang suy nghĩ...". Không lưu vào database. Mã bước của từng flow:

- Mọi tin nhắn gõ tay: `checking_message` (chỉ khi bật guardrail), rồi `understanding_request` trước khi orchestrator phân loại. Lượt bấm thẻ bỏ qua hai bước này.
- `advice`: `searching_web` (detail là câu tìm), `writing_answer`.
- `normal_answer`: `writing_answer`.
- `edit_plan`: `editing_plan`. Không có bước nào sau lời gọi LLM: stream bị client đóng sẽ dừng ở `yield` kế tiếp, nên một `yield` giữa model và lúc lưu plan hoặc xếp job sẽ làm mất thay đổi.
- `edit_plan` giữ plan ở một lựa chọn mỗi chặng và một chỗ ở: `add_transport_option` thay mọi option cùng chặng bằng option mới (trường `choose` bị bỏ qua), `update_transport_option` chỉ đổi các trường được gửi của một option (giờ khởi hành gửi dạng `HH:MM`, ngày lấy theo chặng) và viết lại item lịch trình gắn với option đang chọn, `set_accommodation` với `accommodation` mới bỏ các chỗ ở khác (với `accommodation_id` thì chọn chỗ ở có sẵn). Sau khi qua `check_plan`, `choices_from_plan` đọc lại `transport`/`stay` của request từ lựa chọn trong plan; nếu khác request thì `trips.save_plan` ghi luôn request mới cùng plan (trip tạo bằng AI không có `transport`/`stay` nên giữ nguyên null).
- `discover`: thẻ hỏi nhu cầu không có bước; khi gợi ý: `searching_web` (detail là các câu tìm, nối bằng " · "), `suggesting_destinations`.
- `create_trip`: không có bước nào, vì không có `yield` nào được đứng trước lúc lưu form: form phải được lưu cả khi client đã rời đi.
- `hotel_search` / `flight_search`: `searching_hotels` / `searching_flights` (detail là câu tìm kèm tháng), `writing_options`. Thẻ chờ ngày không có bước.

Các câu trả lời cố định (bị chặn, hỏi lại, chưa mở trip) không thêm bước nào.

## Các quy tắc code đè lên lựa chọn của orchestrator

- Orchestrator hỏi lại vì chưa rõ câu hỏi (`needs_clarification`): lưu `advice` với `metadata = {"clarify": true}` (`src/orchestration/orchestrator.py:111-114`).
- Orchestrator chọn một flow không có trong `CATALOG` (kể cả `web_lookup` cũ), hoặc không chọn được flow nào sau một lần sửa: chạy `normal_answer` với `NoParams`, không tìm web (`src/orchestration/task_planner.py:128`).
- Orchestrator chia câu hỏi thành nhiều bước: chỉ bước đầu tiên chạy, các bước sau bị bỏ (`src/orchestration/task_planner.py:125-126`).
- `discover` khi đã có thẻ hỏi nhu cầu đang mở (người dùng gõ thay vì bấm): đóng thẻ đó rồi gợi ý luôn, không mở thẻ mới (`src/orchestration/flows/discover.py:110-112`).
- `hotel_search` hoặc `flight_search` khi params, trip đang mở và draft đều không có ngày (khách sạn cần cả `check_in` và `check_out`, vé cần `depart`), ngày đó đã qua hoặc sai luật: lưu thẻ chờ ngày `need_dates` thay vì tìm (`src/orchestration/flows/booking.py:125-126`). Vé mặc định là khứ hồi: có `depart` mà không có ngày về (từ params, trip hay draft) thì cũng mở thẻ, toggle ở Khứ hồi và `depart` điền sẵn (`src/orchestration/flows/booking.py:122-124`); chỉ tìm luôn khi có ngày về hoặc `trip_type` là `one_way`. `one_way` bỏ mọi ngày về, kể cả của trip hay draft và của chính params (`src/orchestration/flows/booking.py:101-102`). Thẻ lưu `prefill` (nơi đi, nơi đến, loại vé, ngày đã biết) để frontend điền sẵn. Ngày lấy từ params được lưu vào `request_draft` khi draft chưa có ngày. Vé luôn có nơi đi: `origin` của params, rồi trip đang mở, `request_draft`, thành phố hiện tại (`default_origin`), cuối cùng là Hà Nội. `origin` của params chỉ được lưu vào `request_draft` khi khác nơi đi đã biết và có trong tin nhắn (so không dấu, `fold_place`), để nơi đi orchestrator chép lại từ draft không bị lưu lại; thành phố hiện tại thì không bao giờ lưu (`src/orchestration/flows/booking.py:105-112`). Link đặt phòng hoặc đặt vé lấy nơi đến theo thứ tự: `place` / `destination` của params, nơi model trả về, rồi trip đang mở hoặc draft.
- Bấm Tìm trên thẻ chờ ngày: thẻ đóng với `chosen` (ngày, nơi đi, nơi đến lần tìm sẽ dùng) để frontend hiện card tóm tắt (`_check_follow_up`, `src/orchestration/state_manager.py`). Nơi đi là nơi gửi lên, rồi `prefill.origin`; nơi đến là nơi gửi lên, rồi `prefill.destination`. Nếu một trong hai khác `prefill` (so bằng `fold_place`), `query` của thẻ đang nêu nơi cũ nên code viết lại câu tìm (`rebuilt_query`, `src/orchestration/flows/booking.py`), tiếng Việt khi câu hỏi của thẻ là tiếng Việt. Nơi đến gõ trên thẻ không được lưu vào `request_draft`.
- `edit_plan` khi không có trip đang mở có plan: trả câu cố định "Hãy mở chuyến đi bạn muốn thay đổi rồi nhắn lại cho mình nhé." (`src/orchestration/flows/edit_plan.py:141-143`).
- `edit_plan` trả lời bằng ngôn ngữ của tin nhắn, không theo ngôn ngữ của trip: model viết lời giải thích theo ngôn ngữ của `<request>`, còn nội dung item trong plan vẫn theo `language` của trip (`plan_editor_prompt`, `src/core/prompts.py`). Dưới lời giải thích, code viết khối "Đã đổi:" / "Changed:", mỗi thay đổi một dòng, không kèm id (`change_line`, `src/orchestration/flows/edit_plan.py`); tiếng Việt khi tin nhắn có chữ cái tiếng Việt (`localized`), nên tiếng Việt gõ không dấu nhận các dòng này bằng tiếng Anh. Đổi request (ngày, số người, nơi đi, ngôn ngữ) cũng có dòng nêu trường đã đổi, trước câu báo đã bắt đầu lập lại kế hoạch. Đổi request sai luật (ngày đi đã qua, ngày về trước ngày đi, quá 30 ngày) được trả lời bằng lý do theo ngôn ngữ tin nhắn, không nêu tên trường (`problem_line`, `src/orchestration/flows/edit_plan.py`, từ `request_problems`, `src/domain/trip_request.py`); API tạo trip vẫn trả câu tiếng Anh của `validate_request`. Ngôn ngữ của các dòng do code viết theo dấu, còn lời giải thích theo model, nên một tin nhắn tiếng Anh có tên địa điểm có dấu sẽ nhận các dòng này bằng tiếng Việt.

## Ranh giới dễ nhầm

- `normal_answer` và `advice`: chào hỏi, trò chuyện và câu hỏi mà plan đang mở đã trả lời được là `normal_answer`. Mọi câu hỏi du lịch khác, kể cả mẹo chung không gắn địa điểm, là `advice` và luôn tìm web.
- `advice` và `create_trip`: nói muốn đi đâu đó kèm một câu hỏi (ở đâu, đi bằng gì, xem gì) là `advice`. Chỉ khi nhờ thẳng "lên plan", "tạo trip" mới ra `create_trip`.
- `advice` và `hotel_search`: hỏi khách sạn ở một nơi cụ thể (giá, số sao) là `hotel_search`, có thẻ. Hỏi chung nên ở khu nào là `advice`.
- `discover` và `advice`: chưa có điểm đến và cần ý tưởng là `discover`. Đã nêu điểm đến và hỏi về nó là `advice`.
- `advice` với `clarify` và thẻ hỏi nhu cầu: thẻ hỏi thông tin cơ bản của chuyến đi khi đang tìm điểm đến. `clarify` là orchestrator không hiểu câu hỏi.
