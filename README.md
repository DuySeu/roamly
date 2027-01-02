<h1 align="center">
  <img src="frontend/public/roamly-branding.svg" alt="Roamly" width="480">
</h1>

<p align="center">
  Từ một form hoặc một đoạn chat đến lịch trình từng ngày, có nguồn và xuất được Excel.
</p>

<p align="center">
  <a href="https://github.com/DuySeu/ai-trip-planner/actions/workflows/test.yml"><img src="https://github.com/DuySeu/ai-trip-planner/actions/workflows/test.yml/badge.svg" alt="Test"></a>
  <img src="https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/node-24-339933?logo=node.js&logoColor=white" alt="Node 24">
  <img src="https://img.shields.io/badge/postgres-17-4169E1?logo=postgresql&logoColor=white" alt="Postgres 17">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="License: MIT"></a>
</p>

Roamly là ứng dụng web lên kế hoạch du lịch bằng AI. Người dùng điền form hoặc chat (hỏi gợi ý điểm đến, tìm khách sạn và vé). Backend tra cứu web, thời tiết, tỷ giá rồi viết lịch trình từng ngày trong giới hạn ngân sách. Người dùng chat tiếp để sửa lịch trình, rồi xuất ra file `.xlsx` theo template có sẵn. Ứng dụng chạy được hoàn toàn bằng model miễn phí trên OpenRouter, có giới hạn quota và rate limit cho môi trường public.

## Tính năng

- **Lên kế hoạch từ form hoặc chat**: chat có bộ câu hỏi 6 bước, gợi ý tối đa 3 điểm đến, rồi điền sẵn form tạo trip.
- **Lịch trình có nguồn**: mỗi giá ghi rõ lấy từ nguồn (có link) hay là ước tính; link, thời tiết và tỷ giá do code đặt, không do model bịa.
- **Thời tiết và tiền tệ**: dự báo khi chuyến đi trong 16 ngày, còn lại dùng thời tiết cùng kỳ năm trước. Chuyến nước ngoài hiện cả VND và tiền địa phương.
- **Chat để sửa plan**: hỏi về lịch trình, tra thông tin mới, đổi một phần; đổi ngày, số người hoặc nơi đi thì lập lại plan.
- **Tìm khách sạn và vé** (máy bay, tàu, xe) ngay trong chat.
- **Xuất Excel** giữ nguyên sheet, công thức và validation của `data/trip-template.xlsx`.
- **Chịu lỗi model**: model bị rate limit, chậm hoặc trả sai định dạng thì chuyển sang model kế tiếp; mọi output có cấu trúc được kiểm tra schema và sửa một lần.
- **Giới hạn chi phí**: tối đa 6 lần gọi LLM mỗi plan, trần gọi LLM và Tavily mỗi ngày, rate limit theo IP và theo tên.
- **Song ngữ**: giao diện tiếng Anh và tiếng Việt; AI trả lời theo ngôn ngữ người dùng viết.

## Kiến trúc

```mermaid
flowchart LR
    Browser["Trình duyệt<br/>React + Vite"] -->|HTTP| API["API<br/>FastAPI"]
    API --> DB[("Postgres 17<br/>trips, jobs, cache")]
    Worker["Worker<br/>tạo plan"] -->|"lease job<br/>FOR UPDATE SKIP LOCKED"| DB
    API --> LLM["LLM<br/>OpenRouter / OpenAI / Bedrock"]
    Worker --> LLM
    API --> Ext["Tavily, Open-Meteo,<br/>tỷ giá"]
    Worker --> Ext
```

- Pipeline cố định trong code, không phải agent loop. Mỗi tin nhắn chat luôn chỉ có 2 lần gọi LLM (guardrail và orchestrator), cộng tối đa 1 lần để viết câu trả lời.
- Tạo plan chạy trong worker riêng, lấy job từ bảng `jobs` của Postgres; không cần Redis hay message queue.
- Hai cách chạy, chọn bằng `ARCHITECTURE`:
  - `microservice` (mặc định): frontend (nginx, port 8080) và API (port 8000) là hai service.
  - `monolithic`: API phục vụ luôn frontend trên port 8000, API nằm dưới `/api`.
  - Worker luôn là service riêng. Cách chuyển giữa hai chế độ: [GUIDELINE.md](GUIDELINE.md#chuyển-architecture).

| Thành phần | Công nghệ |
| --- | --- |
| Frontend | React 19, TypeScript, Vite, Tailwind, TanStack Query |
| Backend | Python 3.12, FastAPI, psycopg 3 (không ORM) |
| Database | Postgres 17, migration SQL đánh số trong `sql/migrations` |
| AI | OpenRouter (model miễn phí), OpenAI hoặc AWS Bedrock |
| Dữ liệu ngoài | Tavily (web search), Open-Meteo (thời tiết, địa điểm), API tỷ giá miễn phí |
| Deploy | Docker, Fly.io, GitHub Actions |

## Yêu cầu

- Docker có Compose
- API key: một provider LLM (`OPENROUTER_API_KEY`, `OPENAI_API_KEY` hoặc AWS credential cho Bedrock) và `TAVILY_API_KEY`
- Chỉ cần khi chạy ngoài Docker: Python 3.12, [uv](https://docs.astral.sh/uv/), Node 24

## Bắt đầu nhanh

```bash
git clone https://github.com/DuySeu/ai-trip-planner.git
cd ai-trip-planner
cp .env.example .env    # điền DB_*, API key, *_MODEL và DAILY_*_CEILING
docker compose up -d --build
```

| | URL |
| --- | --- |
| Frontend | <http://localhost:8080> |
| API | <http://localhost:8000> |
| Swagger | <http://localhost:8000/docs> |
| Health check | <http://localhost:8000/health>, <http://localhost:8000/ready> |

API và worker tự áp migration khi khởi động. Muốn chạy API và frontend chung một port: `docker compose up -d --build db worker app`, rồi mở <http://localhost:8000>.

## Cấu hình

Mọi biến nằm trong [.env.example](.env.example); biến không bắt buộc có mặc định trong `src/core/settings.py`. Thiếu biến bắt buộc hoặc giá trị sai thì API và worker dừng ngay khi khởi động và liệt kê mọi lỗi.

| Biến | Ý nghĩa |
| --- | --- |
| `DB_*` | Kết nối Postgres |
| `LLM_PROVIDER` | `openrouter` (mặc định), `openai` hoặc `bedrock` |
| `GUARD_MODEL`, `ORCHESTRATOR_MODEL`, `CHAT_MODEL` | Model id của provider đang chọn, mỗi biến một id |
| `TAVILY_API_KEY` | Web search |
| `DAILY_LLM_CEILING_NEW_TRIPS`, `DAILY_LLM_CEILING_CHAT`, `DAILY_TAVILY_CEILING` | Trần số lần gọi mỗi ngày; trần chat phải lớn hơn trần trip mới |
| `ENVIRONMENT` | `dev`: log chữ có màu; `production`: mỗi log một dòng JSON |
| `ARCHITECTURE` | `microservice` hoặc `monolithic` |
| `CORS_ORIGINS` | Origin của frontend khi chạy `microservice` |
| `IP_*`, `USER_*` | Rate limit theo IP và theo tên |

## Deploy

Production chạy trên Fly.io, deploy bằng GitHub Actions khi push vào `main`:

| App | Cấu hình | Workflow |
| --- | --- | --- |
| `ai-trip-api` (API và worker, hai process group) | [fly.toml](fly.toml) | `deploy-api.yml` |
| `ai-trip-web` (frontend, nginx) | [frontend/fly.toml](frontend/fly.toml) | `deploy-web.yml` |

Migration chạy một lần mỗi lần deploy (`release_command`). Trên Fly, đặt `ENVIRONMENT=production` để log ra JSON. Các bước chi tiết, gồm chuyển sang `monolithic`, xem [GUIDELINE.md](GUIDELINE.md).

## Phát triển

Chạy Postgres bằng Docker; API, worker và frontend chạy ở terminal để có hot reload:

```bash
uv sync --active --inexact
docker compose up -d db
PYTHONPATH=src python scripts/migrate.py

PYTHONPATH=src uvicorn api.main:app_factory --factory --reload                    # API
PYTHONPATH=src watchfiles --filter python service.worker.worker.main src         # worker
cd frontend && npm install && npm run dev                                         # frontend
```

Kho chuyến đi thật (tùy chọn): đặt các file Excel đã điền theo `data/trip-template.xlsx` vào `data/trips/` (không vào git), xem báo cáo trước rồi nhập. Mỗi lần nhập thay toàn bộ kho, có một file lỗi thì không ghi gì. Lệnh ghi vào database mà `DB_*` trỏ tới.

```bash
PYTHONPATH=src python scripts/import_trips.py data/trips --check   # chỉ in báo cáo: điểm đến khớp nơi nào, ghi chú cần soát
PYTHONPATH=src python scripts/import_trips.py data/trips
```

Sau khi nhập, xem kho ở `/dashboard?tab=ontology`.

Test và lint (CI chạy cùng các lệnh này trên mỗi pull request vào `main`):

```bash
pytest                       # unit + integration, dùng database <DB_NAME>_test
ruff check <paths> && mypy <paths>
cd frontend && npm run lint && npm test && npm run build
```

Test dùng model và search giả, không gọi dịch vụ ngoài. Hướng dẫn dev đầy đủ và các lỗi thường gặp: [GUIDELINE.md](GUIDELINE.md).

## Cấu trúc thư mục

```text
src/
  api/            FastAPI: routes, schema, middleware, rate limit
  orchestration/  guardrail, orchestrator và mỗi luồng chat một module
  planning/       viết và sửa lịch trình
  research/       web search, thời tiết, tỷ giá
  domain/         model và quy tắc nghiệp vụ thuần
  db/             repository (psycopg 3) và connection pool
  service/worker/ worker tạo plan và dọn dẹp hằng ngày
  core/           settings, logging, hằng số
sql/              migrations/ (đánh số) và queries/ (named query)
frontend/         React + Vite
tests/            unit/ và integration/
docs/             tài liệu API, intent chat, schema database
```

## Tài liệu

- [GUIDELINE.md](GUIDELINE.md): cài đặt, chạy dev và production, chuyển architecture, sự cố thường gặp
- [docs/api.md](docs/api.md): endpoint, body, response và mã lỗi
- [docs/chat-intents.md](docs/chat-intents.md): intent chat, guardrail và orchestrator
- [docs/intent-flow.html](docs/intent-flow.html): sơ đồ luồng chat theo service
- [docs/database-schema.drawio](docs/database-schema.drawio): schema database
- [REQUIREMENTS.md](REQUIREMENTS.md): yêu cầu chức năng và phi chức năng

## Đóng góp

1. Tạo branch từ `main` và mở pull request vào `main`; CI (`test.yml`) phải pass.
2. Đổi schema bằng file migration mới trong `sql/migrations/`, không sửa file đã áp dụng.
3. Đổi hành vi (route, intent, luồng chat, schema) thì cập nhật tài liệu tương ứng trong `docs/` trong cùng thay đổi.
4. Không commit `.env` hay API key.

## License

[MIT](LICENSE) © 2026 DuySeu
