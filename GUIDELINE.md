# Roamly

## Chuẩn bị

Cần Docker (có Compose), uv, Python 3.12 và Node 24 cho frontend. Các lệnh dev bên dưới giả định virtual environment Python đã được kích hoạt.

Tạo file cấu hình ở root rồi điền các giá trị:

```bash
cp .env.example .env
```

- Bắt buộc: `DB_*`, `TAVILY_API_KEY`, `GUARD_MODEL`, `ORCHESTRATOR_MODEL`, `CHAT_MODEL`, `DAILY_LLM_CEILING_NEW_TRIPS`, `DAILY_LLM_CEILING_CHAT`, `DAILY_TAVILY_CEILING`, và key của provider đang chọn. Các biến còn lại có mặc định trong `src/core/settings.py`.
- `LLM_PROVIDER` chọn provider cho cả app: `openrouter` (mặc định, cần `OPENROUTER_API_KEY`), `openai` (cần `OPENAI_API_KEY`) hoặc `bedrock` (chỉ model Claude; dùng `AWS_*` hoặc chuỗi credential mặc định của AWS). Các biến `*_MODEL` phải là model id của provider đó; với OpenRouter, id lấy trong `src/core/constants.py`. Đổi provider chỉ cần sửa `.env` rồi chạy lại API và worker.
- `DAILY_LLM_CEILING_CHAT` phải lớn hơn `DAILY_LLM_CEILING_NEW_TRIPS`, nếu không API và worker sẽ dừng ngay khi khởi động. Cả hai cùng so với tổng số lần gọi LLM trong ngày; phần chênh lệch là quota dành riêng cho chat.
- `ENVIRONMENT`: `dev` (mặc định) ghi log thành dòng chữ có màu; `production` ghi mỗi log thành một dòng JSON (dùng trên Fly, cho ai-ops đọc).
- `ARCHITECTURE`: `microservice` (mặc định) hoặc `monolithic`. Xem mục [Chuyển architecture](#chuyển-architecture).
- Để `DB_HOST=localhost`. Khi chạy trong Docker, compose tự đổi thành `db`, nên một file `.env` dùng được cho cả dev và production.

## Production

Chạy cả 4 service (Postgres, API, worker, frontend) bằng Docker:

```bash
docker compose up -d --build
docker compose logs -f api worker
```

- Frontend: http://localhost:8080
- API: http://localhost:8000, Swagger ở http://localhost:8000/docs
- `api` và `worker` tự áp migration khi khởi động.
- Sửa `.env` thì chỉ cần `docker compose up -d api worker`; sửa code thì thêm `--build`.
- Chạy nhiều worker song song: `docker compose up -d --scale worker=3`.

URL của API được gắn vào bundle frontend lúc build. Khi deploy lên domain thật, sửa build arg `VITE_API_BASE_URL` của service `frontend` và `CORS_ORIGINS` của service `api` trong `docker-compose.yml`, rồi build lại.

## Dev

Chỉ Postgres chạy trong Docker; API, worker và frontend chạy ở terminal để có hot reload. Mọi lệnh Python chạy trong venv đang kích hoạt.

```bash
uv sync --active --inexact
docker compose up -d db
PYTHONPATH=src python scripts/migrate.py
```

Mỗi lệnh sau một terminal:

```bash
# API, reload khi sửa code
PYTHONPATH=src uvicorn api.main:app_factory --factory --reload

# Worker, khởi động lại khi sửa file .py trong src. Truyền tên hàm chứ không truyền lệnh
# "python -m ...": trên Windows lệnh đó chạy Python gốc, không có package của .venv
PYTHONPATH=src watchfiles --filter python service.worker.worker.main src

# Frontend
cd frontend && npm install && npm run dev
```

- Frontend đọc `frontend/.env` (mẫu ở `frontend/.env.example`). `VITE_API_MOCK=true` trả dữ liệu giả ngay trong trình duyệt; đặt `false` để gọi backend thật ở `VITE_API_BASE_URL`.
- Không cần đặt `CORS_ORIGINS` khi dev, giá trị mặc định đã cho phép frontend dev server.
- Khi worker khởi động lại giữa chừng, job đang chạy sẽ được chạy lại sau khi lease hết hạn, và các lượt gọi LLM của job đó bị mất.
- `uv sync` cần `--active` để cài vào venv đang kích hoạt; thiếu nó uv sẽ tạo `./.venv` riêng trong repo. `--inexact` giữ lại các package khác đã có trong venv.

Test và lint:

```bash
pytest
cd frontend && npm test && npm run lint && npm run build
```

## Chuyển architecture

Biến `ARCHITECTURE` quyết định frontend chạy ở đâu. Worker trong cả hai chế độ đều là process riêng, không cần đổi gì.

| | `microservice` (mặc định) | `monolithic` |
| --- | --- | --- |
| Frontend | Service riêng (nginx), port 8080 | API phục vụ luôn `frontend/dist`, port 8000 |
| API | `http://localhost:8000/...` | `http://localhost:8000/api/...` |
| `/health`, `/ready`, `/docs` | Ở gốc | Ở gốc |
| `VITE_API_BASE_URL` khi build frontend | URL đầy đủ của API | `/api` |
| `CORS_ORIGINS` | Cần, là origin của frontend | Không cần (cùng origin) |

Frontend đọc `VITE_API_BASE_URL` lúc build, nên mỗi lần đổi chế độ phải build lại frontend.

### Docker (local)

Sang `monolithic`:

```bash
docker compose stop api frontend
docker compose up -d --build db worker app
```

Mở <http://localhost:8000>. Service `app` build image với `--target monolithic`, tự đặt `ARCHITECTURE=monolithic` và tự build frontend với `VITE_API_BASE_URL=/api`, nên không cần sửa `.env`.

`app` thuộc profile `monolithic`, nên `docker compose down` không tắt nó (và báo network `Resource is still in use`). Tắt tất cả bằng:

```bash
docker compose --profile monolithic down
```

Về `microservice`:

```bash
docker compose stop app
docker compose up -d --build
```

Frontend ở <http://localhost:8080>, API ở <http://localhost:8000>. Không chạy `app` cùng lúc với `api`, vì cả hai dùng port 8000.

### Chạy tay (không Docker)

Sang `monolithic`:

```bash
cd frontend && VITE_API_BASE_URL=/api VITE_API_MOCK=false npm run build && cd ..
ARCHITECTURE=monolithic PYTHONPATH=src uvicorn api.main:app_factory --factory
PYTHONPATH=src python -m service.worker.worker   # terminal khác
```

- Chạy `uvicorn` từ thư mục gốc, vì API tìm frontend ở `frontend/dist`. Thiếu `frontend/dist/index.html` thì API dừng ngay khi khởi động.
- Đặt `VITE_API_MOCK=false` khi build, nếu không bundle sẽ dùng dữ liệu giả từ `frontend/.env`.
- Sửa frontend thì phải build lại; `npm run dev` không dùng được trong chế độ này.

Về `microservice`: bỏ `ARCHITECTURE` (hoặc đặt `ARCHITECTURE=microservice`), chạy lại API, rồi chạy frontend như mục [Dev](#dev).

### Fly.io

Kiến trúc trên Fly do biến repository `ARCHITECTURE` của GitHub quyết định (Settings → Secrets and variables → Actions → Variables), không sửa file nào:

- `deploy-api.yml` build image với `--build-target monolithic` khi biến là `monolithic`, còn lại (hoặc chưa đặt) build image chỉ có API. Image `monolithic` tự đặt `ARCHITECTURE=monolithic`, nên `fly.toml` không đặt biến này (đặt trong `[env]` sẽ ghi đè image).
- `deploy-web.yml` bỏ qua khi biến là `monolithic`.

Sang `monolithic`:

1. Đặt biến `ARCHITECTURE` = `monolithic`.
2. Chạy tay workflow `Deploy API` (Actions → Deploy API → Run workflow); đổi biến không tự deploy.
3. Kiểm tra `https://ai-trip-api.fly.dev`, rồi tắt frontend cũ: `flyctl scale count 0 -a ai-trip-web`.

Về `microservice`:

1. Đặt biến `ARCHITECTURE` = `microservice` (hoặc xóa biến).
2. Bật lại frontend: `flyctl scale count 1 -a ai-trip-web`.
3. Kiểm tra `VITE_API_BASE_URL` trong `frontend/fly.toml` trỏ đúng URL API, và `CORS_ORIGINS` của API (đặt bằng `[env]` hoặc `flyctl secrets set`) có origin của frontend.
4. Chạy tay `Deploy API` rồi `Deploy Web`.

Deploy tay từ máy (`flyctl deploy` ở root) không đọc biến GitHub: thêm `--build-target monolithic` cho `monolithic`, bỏ đi cho `microservice`. Port, process `worker` và health check giống nhau ở cả hai chế độ.

## Sự cố thường gặp

`password authentication failed` hoặc `Role "..." does not exist` khi migrate: Postgres chỉ đọc `DB_USER`, `DB_PASSWORD`, `DB_NAME` lần đầu tạo volume. Nếu đổi các giá trị này sau đó, hoặc đặt `DB_*` về giá trị cũ, hoặc xóa volume để tạo lại (mất toàn bộ dữ liệu trong database):

```bash
docker compose --profile monolithic down -v
docker compose up -d --build
```

Tài liệu các endpoint ở `docs/api.md`.
