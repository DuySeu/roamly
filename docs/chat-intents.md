# Intent của tin nhắn chat

Mỗi tin nhắn của người dùng được orchestrator (`OrchestratorAgent`) đọc cùng 10 tin nhắn gần nhất, rồi chọn một trong 7 flow của `CATALOG` (`src/orchestration/task_planner.py:29`). Flow được chọn quyết định intent của câu trả lời (`FLOW_INTENT`, `src/orchestration/task_planner.py:90`), và intent đó được lưu ở `messages.intent`; phần có cấu trúc của câu trả lời nằm ở `messages.metadata` (bảng ở `docs/api.md`, mục `GET /conversations/{conversation_id}`). Nhiều flow có thể chung một intent: flow quyết định chạy gì, intent quyết định frontend hiển thị gì. Mô tả của từng flow trong `CATALOG` là thứ duy nhất orchestrator dựa vào để chọn, nên muốn đổi cách phân loại thì sửa mô tả đó. Tên gọi flow, agent, purpose và biến model ở `docs/naming.md`.

## Params orchestrator trả cho từng flow

Trong cùng một lần gọi, orchestrator trả thêm `params` cho step nó chọn, theo model params của flow đó (`AgentSpec.params`; các model nằm trong file của flow ở `src/orchestration/flows/`). Orchestrator nhận thêm `<today>`, `<trip>` (ngày đi, ngày về, số người của trip đang mở có plan; không gửi plan) và `<draft>` (`request_draft` của cuộc chat) để điền params từ cả cuộc chat: chỉ điều người dùng đã nói, `<draft>` thắng câu chat cũ trừ khi tin nhắn mới đổi giá trị đó. Prompt liệt kê params của mỗi agent, sinh từ các model (`describe_params`, `src/orchestration/routing_schema.py`). Mọi trường đều có thể bỏ trống; trường sai kiểu hoặc không thuộc flow bị bỏ và ghi log, không bao giờ khiến orchestrator phải sửa lại hay rơi về fallback (`check_semantics`). Flow nào không nhận được trường cần thiết thì lấy từ trip đang mở, `request_draft` hoặc mặc định như trước. Mỗi tin nhắn chỉ luôn có hai lần gọi LLM (guardrail, orchestrator); flow thêm nhiều nhất một lần để viết câu trả lời.

| Flow | Model | Params |
|---|---|---|
| `normal_answer`, `advice` | `NoParams` | không có (`advice` vẫn dùng `step.task` làm câu tìm web) |
| `discover` | `DiscoverParams` | `origin`, `start_date`, `end_date`, `month`, `length_days`, `travelers`, `travel_styles`, `budget_amount`, `budget_scope` |
| `create_trip` | `CreateTripParams` | các trường của `discover` cộng `destination_name`, `language`, `notes` |
| `hotel_search` | `HotelParams` | `place`, `check_in`, `check_out` |
| `flight_search` | `FlightParams` | `origin`, `destination`, `depart`, `return`, `trip_type` (`one_way` chỉ khi người dùng nói "một chiều", `round_trip` khi nói "khứ hồi") |
| `edit_plan` | `CallsParams` | `calls`: danh sách hàm cần gọi, mỗi phần tử gồm `name` và `params` (bảng dưới) |

### Các hàm của `edit_plan`

Mọi thay đổi của một tin nhắn nằm trong một step, mỗi thay đổi một lời gọi, chỉ điền giá trị người dùng muốn đổi (`EDIT_FUNCTIONS`, `src/orchestration/flows/edit_plan.py`). Model chỉ chọn tên hàm và giá trị; SQL viết sẵn ở `sql/queries/trip_edits.sql`. Lời gọi có tên lạ hoặc không còn param nào dùng được bị bỏ và ghi log (`clean_calls`, `src/orchestration/routing_schema.py`).

| Hàm | Params | Cách chạy |
|---|---|---|
| `set_travelers` | `travelers` (tổng mới) | Code và SQL. Giá theo đầu người giữ nguyên, số phòng = ⌈số người / 2⌉ |
| `set_transport` | `leg` (`outbound`, `return`, `local`), `mode`, `company` (hãng khách nêu, ghi vào tên vé), `depart_time`, `price` (VND mỗi người) | Code và SQL. Mỗi chặng một lời gọi |
| `set_stay` | `name`, `price` (VND mỗi phòng mỗi đêm) | Code và SQL. Chỗ ở mới phủ cả trip |
| `set_dates` | `start_date`, `end_date`, `fill_new_days` (`yes` khi người dùng đã nói làm gì trong ngày thêm vào) | Code và SQL, lấy lại thời tiết cho ngày chưa có. Cùng độ dài thì dời cả lịch; khác độ dài thì giữ ngày còn trong khoảng mới, bỏ ngày ngoài khoảng, ngày mới để trống |
| `remove_days` | `days` (đánh số từ 1) | Code và SQL. Các ngày sau dời lên, ngày về sớm hơn |
| `edit_days` | `days` (đánh số từ 1, theo số ngày trước khi sửa) | Một lần gọi LLM, chỉ sửa được các ngày này |
| `edit_checklist` | không có | Chung lần gọi LLM với `edit_days` |
| `replan` | `origin`, `language` | Xếp job lập lại cả plan |

## Câu hỏi nào ra intent nào

| Intent | Flow | Câu hỏi có nội dung như thế nào | Ví dụ | Chỉ có trong |
|---|---|---|---|---|
| `advice` | `normal_answer` | Chào hỏi, cảm ơn, tạm biệt, trò chuyện, hỏi app làm được gì; câu hỏi về plan của trip đang mở mà plan đã trả lời được. Không tìm web; có plan thì trả lời từ plan (`NormalAnswerAgent.about_plan`), không có thì `NormalAnswerAgent.general`. `metadata = null` | "xin chào", "Ngày 2 đi những đâu?", "Tổng chi phí bao nhiêu?" | Cả hai |
| `advice` | `advice` | Mọi câu hỏi du lịch còn lại: mẹo chung, thông tin về một địa điểm (ở khu nào, xem gì, đi lại, lễ hội, visa), lời khuyên cho chuyến đi đã có điểm đến, câu hỏi về một nơi trong plan mà plan không trả lời được. **Luôn tìm web** với câu query orchestrator viết trong `step.task` (không có kết quả thì tìm lại với thêm "travel guide"), rồi `AdviceAgent` trả lời. Câu trả lời trích nguồn bằng `[n]`; `metadata = {"searched": true, "search": "ok" \| "empty" \| "failed" \| "quota", "sources": [{"n", "title", "url"}]}`, nguồn đánh số từ 1 theo thứ tự đã lưu, chỉ nguồn có url http(s) (`cited_sources`, `src/orchestration/flows/advice.py`). Search lỗi hoặc hết quota thì vẫn trả lời, `sources = []`, và code thêm câu "Mình không tra web được lúc này, câu trả lời chưa có nguồn kiểm chứng." | "Đi biển nên mang gì?", "Tôi muốn đi Hải Phòng 3 ngày, nên ở khu nào?", "Tháng 7 Đà Nẵng có lễ hội gì?" | Cả hai |
| `discover` | `discover` | Muốn ý tưởng đi đâu, hoặc muốn đi chơi mà chưa có điểm đến. Params ghép vào draft (không gọi LLM để đọc chat); draft còn thiếu thì mở thẻ hỏi nhu cầu 6 bước, đủ rồi thì gợi ý tối đa 3 điểm đến để so sánh, kèm bảng nơi hợp nhất với từng nhu cầu (`DestinationSuggestAgent`, lần gọi LLM duy nhất của flow). Agent dùng nhu cầu trong draft như đã có: không suy luận lại nhu cầu, không chấm điểm, không sửa draft. Trước khi gọi, code xếp hạng các điểm đến trong kho chuyến đi thật theo draft (`rank_places`, `src/domain/destination_ranking.py`: bỏ nơi vượt 120% ngân sách hoặc không chung phong cách nào, giữ tối đa 5) và đưa vào prompt trong `<real_trips>`; thẻ trùng một nơi trong số đó được code gắn `real_trips`. Kho trống hoặc không nơi nào hợp thì prompt và thẻ như khi không có kho | "Tôi muốn đi du lịch biển", "gợi ý chỗ đi chơi cuối tuần" | Cả hai |
| `booking_search` | `hotel_search` | Tìm khách sạn ở một nơi đã nêu tên, hoặc giá mỗi đêm | "Khách sạn 4 sao ở Đà Nẵng giá bao nhiêu một đêm?" | Cả hai |
| `booking_search` | `flight_search` | Tìm vé máy bay, tàu, xe giữa hai nơi, hoặc giá vé | "vé máy bay Hà Nội đi Đà Nẵng" | Cả hai |
| `create_trip` | `create_trip` | Nhờ thẳng app lên plan cho một trip mới ngay bây giờ, hoặc trả lời "có", "ok", "yes" ngay sau khi assistant hỏi có muốn lên plan không. Form điền sẵn từ params và draft, tọa độ điểm đến lấy từ tìm địa điểm theo `destination_name`; không gọi LLM sau orchestrator | "Tạo plan trip Đà Lạt 3 ngày cho 2 người đi từ Hà Nội cho tôi" | Cả hai, trừ khi muốn sửa trip đang mở |
| `edit_plan` | `edit_plan` | Sửa trip đang mở: lịch từng ngày, ngày đi/về, số người, vé và phương tiện, khách sạn, checklist, nơi đi, ngôn ngữ; hoặc trả lời muốn thêm gì vào ngày trống | "Đổi ngày 2 sang đi Cát Bà", "thêm 1 người", "vé về 350k" | Chat của trip |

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
- `edit_plan` chạy theo thứ tự (`run`, `src/orchestration/flows/edit_plan.py`): các hàm code làm được (ngày, bỏ ngày, số người, phương tiện, chỗ ở) tính plan và request mới; nếu ngày thay đổi thì lấy thời tiết (Open-Meteo, qua cache), lỗi thì để trống; nếu có `edit_days`, `edit_checklist` hoặc `fill_new_days` thì gọi LLM đúng một lần (thêm một lần sửa khi câu trả lời sai); `check_plan`; rồi một transaction khóa trip, kiểm tra `plan_revision`, chạy các query của từng hàm và `finish_trip_edit` (`save_edit`, `src/db/repositories/trip_edits.py`). `plan_revision` tăng đúng 1 dù gọi bao nhiêu hàm. Không có `edit_days` thì không gọi LLM nào sau orchestrator.
- Lần gọi LLM của `edit_plan` (`propose_edit`, `src/planning/plan_editor.py`) chỉ nhận đầy đủ các ngày được sửa, tên mục của các ngày khác, vé và chỗ ở đang chọn, và checklist khi được gọi. Thao tác chạm tới ngày khác, checklist không được gọi, vé hoặc chỗ ở bị `apply_edit` từ chối.
- `discover`: thẻ hỏi nhu cầu không có bước; khi gợi ý: `searching_web` (detail là các câu tìm, nối bằng " · "), `suggesting_destinations`.
- `create_trip`: không có bước nào, vì không có `yield` nào được đứng trước lúc lưu form: form phải được lưu cả khi client đã rời đi.
- `hotel_search` / `flight_search`: `searching_hotels` / `searching_flights` (detail là câu tìm kèm tháng), `writing_options` (chỉ khi tìm được kết quả). Thẻ chờ ngày không có bước.

Các câu trả lời cố định (bị chặn, hỏi lại, chưa mở trip) không thêm bước nào.

## Các quy tắc code đè lên lựa chọn của orchestrator

- Orchestrator hỏi lại vì chưa rõ câu hỏi (`needs_clarification`): lưu `advice` với `metadata = {"clarify": true}` (`src/orchestration/orchestrator.py:123-126`).
- Orchestrator chọn một flow không có trong `CATALOG` (kể cả `web_lookup` cũ), hoặc không chọn được flow nào sau một lần sửa: chạy `normal_answer` với `NoParams`, không tìm web (`src/orchestration/task_planner.py:156`).
- Orchestrator chia câu hỏi thành nhiều bước: chỉ bước đầu tiên chạy, các bước sau bị bỏ (`src/orchestration/task_planner.py:153-154`). Sau câu trả lời, code thêm câu "Mình mới làm phần <việc>. Bạn nhắn tiếp phần còn lại nhé." (`REST_NOTE`, `FLOW_WORK`), không gọi LLM. Flow tự lưu tin nhắn của mình (`discover`, `create_trip`, `hotel_search`, `flight_search`) thì câu này là một tin nhắn `advice` riêng ngay sau đó.
- `discover` khi đã có thẻ hỏi nhu cầu đang mở (người dùng gõ thay vì bấm): đóng thẻ đó rồi gợi ý luôn, không mở thẻ mới (`src/orchestration/flows/discover.py:118-120`).
- `hotel_search` hoặc `flight_search` khi params, trip đang mở và draft đều không có ngày (khách sạn cần cả `check_in` và `check_out`, vé cần `depart`), ngày đó đã qua hoặc sai luật: lưu thẻ chờ ngày `need_dates` thay vì tìm (`src/orchestration/flows/booking.py:154-155`). Vé mặc định là khứ hồi: có `depart` mà không có ngày về (từ params, trip hay draft) thì cũng mở thẻ, toggle ở Khứ hồi và `depart` điền sẵn (`src/orchestration/flows/booking.py:151-153`); chỉ tìm luôn khi có ngày về hoặc `trip_type` là `one_way`. `one_way` bỏ mọi ngày về, kể cả của trip hay draft và của chính params (`src/orchestration/flows/booking.py:130-131`). Thẻ lưu `prefill` (nơi đi, nơi đến, loại vé, ngày đã biết) để frontend điền sẵn. Ngày lấy từ params được lưu vào `request_draft` khi draft chưa có ngày. Vé luôn có nơi đi: `origin` của params, rồi trip đang mở, `request_draft`, thành phố hiện tại (`default_origin`), cuối cùng là Hà Nội. `origin` của params chỉ được lưu vào `request_draft` khi khác nơi đi đã biết và có trong tin nhắn (so không dấu, `fold_place`), để nơi đi orchestrator chép lại từ draft không bị lưu lại; thành phố hiện tại thì không bao giờ lưu (`src/orchestration/flows/booking.py:134-141`). Link đặt phòng hoặc đặt vé lấy nơi đến theo thứ tự: `place` / `destination` của params, nơi model trả về, rồi trip đang mở hoặc draft.
- Tìm web lỗi hoặc hết quota Tavily không làm hỏng lượt chat (`search_web`, `src/orchestration/web_search.py`): `metadata.search` là `ok`, `empty`, `failed` hoặc `quota`. `advice` và `discover` vẫn trả lời, kèm câu báo chưa có nguồn kiểm chứng. `hotel_search` và `flight_search` không có kết quả nào thì không gọi LLM viết thẻ: code trả câu cố định, khác nhau giữa không có kết quả (`empty`) và chưa tra được (`failed`, `quota`), kèm link đặt chỗ; chưa biết điểm đến thì hỏi điểm đến thay cho link. Hết quota LLM vẫn là event `error` như trước.
- Bấm Tìm trên thẻ chờ ngày: thẻ đóng với `chosen` (ngày, nơi đi, nơi đến lần tìm sẽ dùng) để frontend hiện card tóm tắt (`_check_follow_up`, `src/orchestration/state_manager.py`). Nơi đi là nơi gửi lên, rồi `prefill.origin`; nơi đến là nơi gửi lên, rồi `prefill.destination`. Nếu một trong hai khác `prefill` (so bằng `fold_place`), `query` của thẻ đang nêu nơi cũ nên code viết lại câu tìm (`rebuilt_query`, `src/orchestration/flows/booking.py`), tiếng Việt khi câu hỏi của thẻ là tiếng Việt. Nơi đến gõ trên thẻ không được lưu vào `request_draft`.
- `edit_plan` khi không có trip đang mở có plan: trả câu cố định "Hãy mở chuyến đi bạn muốn thay đổi rồi nhắn lại cho mình nhé." (`src/orchestration/flows/edit_plan.py:187-189`).
- `edit_plan` khi không có lời gọi nào dùng được: code tìm tên mục của plan trong tin nhắn (không phân biệt hoa thường và dấu, `find_day`, `src/domain/plan_edit.py`). Khớp đúng một ngày thì sửa ngày đó, còn lại thì hỏi "Bạn muốn đổi gì và vào ngày nào?" mà không gọi LLM.
- `edit_plan` giữ giá cũ khi đổi phương tiện, chỗ ở hoặc thay một điểm tham quan mà không nói giá: giá được đánh dấu `estimate`, bỏ nguồn cũ, và câu trả lời nêu khoản đang tạm giữ, mời người dùng nhắn giá mới. Đổi phương tiện mà không nói giờ thì giữ giờ khởi hành cũ và cũng được báo. Giá người dùng nhắn có `price_basis = visitor`, tính bằng VND trừ khi họ nói rõ tiền khác. Chỉ đổi giá hoặc giờ vé thì trạng thái, ghi chú, địa điểm và chỉ dẫn của vé giữ nguyên.
- `edit_plan` chỉ báo và lưu thay đổi thật (`apply_edit`, `src/domain/plan_edit.py`): thao tác không làm plan khác đi thì không tính, checklist so theo nội dung, bỏ qua id. Nếu cả tin nhắn không đổi gì thì không lưu, `plan_revision` giữ nguyên, và câu trả lời là lời giải thích của model (nếu có) rồi "Chuyến đi đã đúng như vậy rồi, mình không đổi gì.".
- `edit_plan` dời giờ mục khác để nhường chỗ: model gửi `update_item` với `reason: "make_room"`, chỉ được đổi `start_time` và `end_time`, đổi thứ khác thì bị từ chối. Mục đổi giờ bắt đầu được xếp lại theo thứ tự giờ trong ngày. Mọi thay đổi chỉ về giờ, dù `reason` là gì, được báo bằng dòng "Dời giờ X: cũ → mới" ("--:--" khi trước đó mục chưa có giờ). `add_item` không có `start_time` bị từ chối.
- `edit_plan` hỏi có muốn thêm lịch không khi có ngày mới còn trống, khi giờ đi sớm hơn hoặc giờ về muộn hơn. Đi muộn hơn, về sớm hơn, bỏ ngày khiến vé chuyển sang ngày đã có lịch, hoặc đổi loại phương tiện thì nhắc lịch ngày đó có thể không còn khớp. Các câu này do code viết; câu trả lời của người dùng là một tin nhắn mới, orchestrator hiểu nhờ lịch sử chat.
- `edit_plan` chỉ lập lại cả plan khi đổi nơi đi hoặc ngôn ngữ (`replan`). Các hàm khác trong cùng tin nhắn được lưu trước, trong cùng transaction với job; phương tiện hoặc chỗ ở nêu trong tin nhắn đó được cố định trong request của job, kể cả khi trip đang để AI chọn (`replan_request`, `src/domain/trip_edits.py`); `edit_days` bị bỏ qua vì mọi ngày đều được viết lại.
- Một hàm bị từ chối (ngày đi đã qua, ngày về trước ngày đi, quá 30 ngày, số ngày không có trong trip, bỏ hết các ngày, trip trong ngày đặt khách sạn) thì không lưu gì, và trả lời lý do. Lần gọi LLM lỗi hoặc bị từ chối trong khi các hàm code hợp lệ thì vẫn lưu phần code và nói phần lịch trình chưa sửa được.
- `edit_plan` trả lời bằng ngôn ngữ của tin nhắn, không theo ngôn ngữ của trip: model viết lời giải thích theo ngôn ngữ của `<request>`, còn nội dung item trong plan vẫn theo `language` của trip (`plan_editor_prompt`, `src/core/prompts.py`). Dưới lời giải thích, code viết khối "Đã đổi:" / "Changed:", mỗi thay đổi một dòng, không kèm id; id model lỡ viết trong lời giải thích được `without_ids` thay bằng tên của mục đó, id không có trong plan thì bỏ; mọi câu do code viết nằm ở `src/orchestration/edit_replies.py` (`edit_reply`, `change_line`, `problem_line`). Tiếng Việt khi tin nhắn có chữ cái tiếng Việt (`localized`), nên tiếng Việt gõ không dấu nhận các dòng này bằng tiếng Anh, còn một tin nhắn tiếng Anh có tên địa điểm có dấu sẽ nhận bằng tiếng Việt. Lý do từ chối không nêu tên trường (từ `request_problems`, `src/domain/trip_request.py`); API tạo trip vẫn trả câu tiếng Anh của `validate_request`.

## Ranh giới dễ nhầm

- `normal_answer` và `advice`: chào hỏi, trò chuyện và câu hỏi mà plan đang mở đã trả lời được là `normal_answer`. Mọi câu hỏi du lịch khác, kể cả mẹo chung không gắn địa điểm, là `advice` và luôn tìm web.
- `advice` và `create_trip`: nói muốn đi đâu đó kèm một câu hỏi (ở đâu, đi bằng gì, xem gì) là `advice`. Chỉ khi nhờ thẳng "lên plan", "tạo trip" mới ra `create_trip`.
- `advice` và `hotel_search`: hỏi khách sạn ở một nơi cụ thể (giá, số sao) là `hotel_search`, có thẻ. Hỏi chung nên ở khu nào là `advice`.
- `discover` và `advice`: chưa có điểm đến và cần ý tưởng là `discover`. Đã nêu điểm đến và hỏi về nó là `advice`.
- `advice` với `clarify` và thẻ hỏi nhu cầu: thẻ hỏi thông tin cơ bản của chuyến đi khi đang tìm điểm đến. `clarify` là orchestrator không hiểu câu hỏi.
