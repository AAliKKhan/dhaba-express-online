# Dhaba Express Online — Project Specification

> A full-stack FastAPI application automating restaurant (dhaba) operations:
> user authentication, kitchen management, live status updates via SSE,
> and real-time weather-based delivery estimation.

## 1. Tech Stack

| Layer | Technology | Purpose |
|-------|------------|---------|
| Web framework | **FastAPI** (Python 3.12+) | API + static file serving; auto `/docs` |
| ORM / DB | **SQLModel** (SQLAlchemy/Pydantic) | SQLite tables; model = SQL + Pydantic |
| Auth | **pyjwt**, **pwdlib** (Argon2) | JWT tokens (HS256), password hashing, timing-safe verify |
| Validation | **Pydantic v2** | Request/response schemas with custom validators |
| Concurrency | **asyncio.Semaphore**, **TaskGroup** | Kitchen stove limiting, background order processing |
| Live updates | **Server-Sent Events** (`EventSource`) | `GET /orders/{id}/events` streams status changes |
| HTTP client | **httpx2** | Weather API calls (Open-Meteo); lifespan dependency |
| Dev / test tools | **pytest**, **httpx2.MockTransport** | 67 integration tests; fake weather; deterministic timing |
| Deploy | **Vercel** (serverless Python) | `api/index.py` entrypoint; env vars; read‑only FS except `/tmp` |
| Package manager | **uv** | `uv sync`, `uv run fastapi dev`, `uv run pytest` |

## 2. Architecture

```
app/
├── main.py          # FastAPI app: middleware, error handler, /health, routers, static mount
├── config.py        # pydantic-settings from .env; @lru_cache get_settings()
├── database.py      # engine (sqlite:///…), init_db() (tables + menu seed), SessionDep
├── models.py        # SQLModel tables: User, Dish, Order, OrderItem + MENU seed
├── schemas.py       # Pydantic public schemas: UserCreate/Token/DishPublic/MenuFilter/OrderCreate/OrderPublic/StatusEvent/CookStarted/SalesReport
├── security.py      # Argon2 pwdhash, JWT create/decode, get_current_user, require_staff, ensure_staff_account
├── errors.py        # DhabaError hierarchy: BadOrder 400, OrderNotFound 404, CannotCancel 409, UsernameTaken 409, PaymentFailed 402
├── kitchen.py       # claim_waiting_orders(), set_status(), cook_dish(), process_order(), process_all() (TaskGroup+Semaphore)
├── payment_company.py  # pretend payment (random delay/failure .env params)
├── retry.py         # @retry decorator (3 tries on PaymentFailed)
├── services.py      # delivery_minutes() (weather API), take_payment() (retry+timeout), WeatherClient lifespan
├── logs.py          # logging setup (stdout + optional logs/dhaba.log)
├── routers/
│   ├── auth.py      # POST /auth/register, POST /auth/token, GET /auth/me
│   ├── menu.py      # GET /menu (filters), GET /menu/{dish_id}
│   ├── orders.py    # POST /orders, GET /orders, GET /orders/{id}, POST /orders/{id}/cancel, GET /orders/{id}/events
│   ├── kitchen.py   # POST /kitchen/cook (staff, background task)
│   └── reports.py   # GET /reports/sales (staff)
├── services.py
├── static/          # index.html, style.css, app.js (frontend)
└── __init__.py
```

## 3. Data Model

| Model | Fields | Key Constraints |
|-------|--------|-----------------|
| **User** | `id (PK)`, `username (unique, index)`, `password_hash`, `role ("customer"|"staff")`, `created_at` | Timing-safe auth: dummy‑hash verification; staff auto‑created at startup |
| **Dish** | `id (PK)`, `name (unique)`, `price (int, rupees)`, `spicy (bool)`, `available (bool)` | `Nihari` seed: `available=False` (sold out) |
| **Order** | `id (PK)`, `user_id (FK → User.id)`, `status ("placed"|"paying"|"paid"|"cooking"|"delivered"|"failed"|"cancelled")`, `total`, `address`, `note`, `delivery_minutes`, `created_at`, `items (rel)` | Status index; atomic `UPDATE … WHERE status='placed' RETURNING` for claim |
| **OrderItem** | `id (PK)`, `order_id (FK → Order.id)`, `dish_id (FK → Dish.id)`, `dish_name` (snapshot), `quantity (1‑20)`, `unit_price` (snapshot rupees), `line_total` | `line_total = unit_price × quantity` |

**Menu seed (8 dishes):** Chai 80, Naan 40, Lassi 150, Daal 250, Biryani 350 (spicy), Seekh Kabab 450 (spicy), Karahi 1200 (spicy), Nihari 600 (spicy, unavailable).

## 4. API Specification

All endpoints require authentication unless marked **public**. `CurrentUser` supplies role; `StaffUser` requires `role=="staff"` (403 otherwise).

### 4.1 Public endpoints

| Method | Path | Auth | Body / Query | Response | Errors |
|--------|------|------|--------------|----------|--------|
| `GET` | `/health` | none | — | `{status:"ok", app:"Dhaba Express Online"}` | — |
| `POST` | `/auth/register` | none | `UserCreate {username: /^[a-z0-9_]+$/ (strip+lower), password: min‑8}` | `201 UserPublic {id, username, role}` | `409 UsernameTaken` |
| `POST` | `/auth/token` | none | OAuth2 form `username, password` | `Token {access_token, token_type:"bearer"}` | `401 Incorrect username or password` |
| `GET` | `/auth/me` | **user** | — | `UserPublic` | `401` if not authenticated |
| `GET` | `/menu` | none | `MenuFilter {max_price: int≥1, spicy: bool?, search: ≤30 chars icontains}` | `list[DishPublic]` (available only, sorted by name) | — |
| `GET` | `/menu/{dish_id}` | none | `dish_id: int≥1` | `DishPublic` | `404` if not found or `available=False` |

### 4.2 Protected (user‑authenticated) endpoints

| Method | Path | Auth | Body / Query | Response | Errors |
|--------|------|------|--------------|----------|--------|
| `POST` | `/orders` | **user** | `OrderCreate {items: 1‑10 × OrderItemIn (unique dish_id, qty 1‑20), address: 10‑200, note: ≤200}` | `201 OrderPublic {id, status, total, address, note, delivery_minutes, items, item_count}` | `400 BadOrder` (unknown / sold‑out); 422 from Pydantic if validation fails |
| `GET` | `/orders` | **user** | `status: OrderStatus?, limit: 1‑50 (def 20), offset: ≥0` | `list[OrderPublic]` (own orders newest‑first) | — |
| `GET` | `/orders/{order_id}` | **user** or **staff** | — | `OrderPublic` | `404 OrderNotFound` if not owned |
| `POST` | `/orders/{order_id}/cancel` | **user** or **staff** | — | `OrderPublic` | `409 CannotCancel` if status ≠ `"placed"`; `404` if not found |
| `GET` | `/orders/{order_id}/events` | **user** or **staff** | — | `text/event-stream` (SSE of `StatusEvent`) | stops on final status (`delivered`/`failed`/`cancelled`) or after `EVENTS_MAX_SECONDS` |

### 4.3 Staff‑only endpoints

| Method | Path | Auth | Body / Query | Response | Errors |
|--------|------|------|--------------|----------|--------|
| `POST` | `/kitchen/cook` | **staff** | — | `202 CookStarted {waiting: number of claimed placed orders}` | — (triggers `claim_waiting_orders()` → background `process_all()`) |
| `GET` | `/reports/sales` | **staff** | — | `SalesReport {orders: int, by_status: {status→count}, revenue: int (delivered only), best_seller: string|null}` | — |

### 4.4 Error contract

All custom errors extend `DhabaError` (status_code + message). One exception handler in `main.py` converts any `DhabaError` → `JSONResponse {status_code, detail}`.

| Error class | HTTP | Detail |
|-------------|------|--------|
| `BadOrder` | 400 | "This order is not possible" |
| `OrderNotFound` | 404 | "Order not found" |
| `CannotCancel` | 409 | "Only placed orders can be cancelled" |
| `UsernameTaken` | 409 | "Username already taken" |
| `PaymentFailed` | 402 | "Payment failed" |

## 5. Order Lifecycle

```
placed  ──(claim_waiting_orders)──► paying
  │                                   │
  ├─(customer/cancels)─────► cancelled
  └─(payment succeeds)────► paid ──► (stove semaphore) cooking ──► delivered (delivery_minutes from weather)
                                         │
                                         └─(payment fails)────► failed
```

- **Claim**: single atomic `UPDATE Order SET status='paying' WHERE status='placed' RETURNING id, total`; idempotent — pressing “cook” twice never pays an order twice.
- **Payment**: `@retry(times=3, on=PaymentFailed)` wrapping `take_payment()` which calls `payment_company.charge()` inside `asyncio.timeout(settings.payment_timeout)`. Failure rate & max delay from `.env` (`PAYMENT_FAIL_RATE`, `PAYMENT_MAX_DELAY`).
- **Cooking**: `asyncio.Semaphore(settings.stoves)` limits concurrent cooks. `cook_dish()` sleeps `COOK_SECONDS`. One stove per order.
- **Delivery minutes**: `delivery_minutes = 50` if rain > 0 in city (via Open‑Meteo), else `30`. Any weather API error → fallback `30`.
- **Terminal statuses**: `delivered`, `failed`, `cancelled`.

## 6. Authentication & Security

- **Password hashing**: Argon2 via `pwdlib.recommended()`; timing‑safe `authenticate()` always hashes a dummy password even when user not found.
- **JWT**: signed with `settings.secret_key` (`HS256`), payload `{sub: username, exp: now + token_minutes}`. Token expiry via `TOKEN_MINUTES` env var (1‑1440, default 30).
- **`get_current_user`** dependency: decodes JWT, looks up user; `401` if invalid/missing `sub` or user not found.
- **`require_staff`**: returns `403` if `user.role != "staff"`.
- **Staff auto‑creation**: at startup `ensure_staff_account()` reads `STAFF_USERNAME` / `STAFF_PASSWORD` from `.env`; if no user with that username exists, creates `role="staff"` account.
- **Middleware**: records `X-Process-Time` (ms) per request and logs `METHOD URL PATH STATUS PROCESS_TIME ms`.
- **Password‑timing attack mitigation**: `authenticate()` always performs a hash verification; a wrong name and a wrong password take effectively the same time.

## 7. External Services

| Service | Purpose | Env params |
|---------|---------|------------|
| **Open‑Meteo** (`https://api.open-meteo.com/v1/forecast`) | Weather‑based delivery estimation (`delivery_minutes`) | `WEATHER_URL`, `CITY_LAT` (24.86), `CITY_LON` (67.01) |
| **Pretend payment company** (`payment_company.charge`) | Simulates charge with random delay & failure | `PAYMENT_TIMEOUT`, `PAYMENT_FAIL_RATE (0‑1)`, `PAYMENT_MAX_DELAY` |
| **Vercel** | Serverless deployment; env vars; read‑only FS except `/tmp` | `DATABASE_URL`, `SECRET_KEY`, `STAFF_USERNAME`, `STAFF_PASSWORD`, `STOVES`, `COOK_SECONDS`, `PAYMENT_TIMEOUT`, `PAYMENT_FAIL_RATE`, `PAYMENT_MAX_DELAY`, `POLL_SECONDS`, `EVENTS_MAX_SECONDS` |

## 8. Configuration (`.env` defaults)

| Variable | Type | Default / Constraint |
|----------|------|----------------------|
| `APP_NAME` | str | `"Dhaba Express Online"` |
| `DATABASE_URL` | str | `"sqlite:////tmp/dhaba.db"` (Vercel writable `/tmp`) |
| `SECRET_KEY` | str (min‑32) | **required** (no default; generated by `secrets.token_hex(32)`) |
| `ALGORITHM` | str | `"HS256"` |
| `TOKEN_MINUTES` | int (1‑1440) | `30` |
| `STAFF_USERNAME` | str | `"owner"` |
| `STAFF_PASSWORD` | str (min‑8) | **required** |
| `STOVES` | int (1‑10) | `2` |
| `COOK_SECONDS` | float (≥0) | `2` |
| `PAYMENT_TIMEOUT` | float (>0) | `2` |
| `PAYMENT_FAIL_RATE` | float (0‑1) | `0.2` |
| `PAYMENT_MAX_DELAY` | float (≥0) | `3` |
| `WEATHER_URL` | str | `"https://api.open-meteo.com/v1/forecast"` |
| `CITY_LAT` | float | `24.86` |
| `CITY_LON` | float | `67.01` |
| `POLL_SECONDS` | float (>0) | `0.5` |
| `EVENTS_MAX_SECONDS` | float (>0) | `300` (reduced on Vercel to ≤ 30) |

## 9. Testing

- **67 integration tests** across 7 files (`test_1_setup` … `test_7_live`).
- **Test fixtures** (`conftest.py`) provide a temporary SQLite DB, mocked weather via `httpx2.MockTransport`, zero cook/payment‑failure timing (`COOK_SECONDS=0`, `PAYMENT_FAIL_RATE=0`, `PAYMENT_MAX_DELAY=0`, `POLL_SECONDS=0.01`).
- Tests override env vars (database URL, secret key, staff creds, stoves, etc.).
- Every test starts with `SQLModel.metadata.drop_all(engine)` for a clean database.
- Verify: `uv run pytest -q` → all pass.

## 10. Deployment (Vercel)

- **Entry point**: `api/index.py` → `from app.main import app`.
- **Routes**: Vercel `vercel.json` rewrites `/(.*)` to `api/index.py`; FastAPI routes serve API + static `/`.
- **Lifespan**: `init_db()` (table + menu seed) and `ensure_staff_account()` run once at cold start.
- **Filesystem**: read‑only except `/tmp`; SQLite database **must** use `/tmp` path (default `config.py` sets `sqlite:////tmp/dhaba.db`).
- **Logging**: `setup_logging()` tolerates read‑only FS — keeps console (`StreamHandler`) only, skips `FileHandler` on `OSError`.
- **Environment variables**: set in Vercel Project → Settings → Environment Variables (see table above).
- **Function timeout**: keep `EVENTS_MAX_SECONDS ≤ 30` and `COOK_SECONDS`, `PAYMENT_TIMEOUT` low so background tasks finish before the 10 s hobby‑tier limit.
- **Deploy**: `uv sync && uv run fastapi dev` locally; `vercel --prod` for production.

## 11. Branching Model

| Branch | Purpose | Contains |
|--------|---------|----------|
| `main` | Production, deployed to Vercel | Full codebase (latest merged features) |
| `develop` | Integration branch | Pull‑request‑merged features ready for next release |
| `feature/vercel-deployment` | Vercel‑specific fixes (SQLite `/tmp`, logging resilience, `httpx2` dependency) | `config.py`, `logs.py`, `pyproject.toml`, `uv.lock` |
| `feature/ui-polish` | UI / frontend improvements | `app/static/index.html`, `app/static/style.css` |
| `docs/project-specs` | Project specification document | `SPECS.md` |

> **Note**: The three feature branches are stacked (linear) and fast‑forward‑merged into `main`, so `main` contains everything. The `develop` branch is created from `main` after the merge window.

## 12. Milestones

| Milestone | Focus | Key files |
|-----------|-------|-----------|
| 1 | Settings, DB, health, middleware, error handler | `main.py`, `config.py`, `database.py`, `errors.py`, `main.py` middleware/handler |
| 2 | Public schemas (request/response shapes) | `schemas.py` |
| 3 | Menu endpoints (filterable list + detail) | `menu.py`, `models.py` Dish |
| 4 | Auth: register, login, `/me`, staff account creation | `auth.py`, `security.py`, `models.py` User |
| 5 | CRUD orders: create/list/get/cancel + SSE events | `orders.py`, `kitchen.py`, `security.py` |
| 6 | Kitchen: claim orders, concurrent cooking, semaphore | `kitchen.py`, `services.py`, `payment_company.py` |
| 7 | Sales reporting + live‑status SSE | `reports.py`, `orders.py` events |

---
*End of specification.*