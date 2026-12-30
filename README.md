<div align="center">

# Monitoring Akademik Siakang

**Real-time academic monitoring for [Siakang Untirta](https://siakang.untirta.ac.id)** — track new grades and KRS course availability, and get notified instantly via Telegram & WhatsApp.

[![Vue 3](https://img.shields.io/badge/Vue-3.4-42b883?logo=vuedotjs&logoColor=white)](https://vuejs.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Python-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/get-started/)

<img src="./assets/preview.jpeg" alt="Preview Dashboard" width="80%" style="border-radius: 12px; border: 1px solid #e5e7eb;" />

</div>

## Features

| | Grade Monitor | KRS Monitor |
|---|---|---|
| **Transport** | Pure HTTP via [siakang-scrapling](https://github.com/mohfer/siakang-scrapling) — no browser launched | Headless Chromium (Playwright), replays Livewire search inside the page to carry cookies through Cloudflare |
| **Detects** | New/changed grades, IPS/IPK changes, "all grades out" | Target courses becoming available |
| **Notifications** | Per-course, as soon as each grade is released | Per newly-available course |

- **Multi-channel notifications** — Telegram Bot and WhatsApp via [WAHA](https://waha.devlike.pro/) (personal numbers and WhatsApp Groups); at least one must be configured
- **Multi-account** — monitor several NIMs simultaneously, with smart drag-&-drop reordering per category and one-click clone
- **Visual data viewer** — temporary transcript with quality points & credits for grades; green/red indicators for KRS target status
- **Full control from the UI** — start/stop tasks, live logs, clear logs, reset scraped data
- **PIN authentication** — 4-digit PIN gate (`APP_PIN`), responsive layout, dark mode toggle

> [!TIP]
> Per-channel toggles (`NOTIFY_WITHOUT_GRADES_TELEGRAM` / `NOTIFY_WITHOUT_GRADES_WHATSAPP`) let one channel receive full grade details while the other only gets lightweight notification-only messages.

## Tech Stack

- **Frontend** — Vue 3 + Vite + Tailwind CSS, shadcn-vue-style components, served as a static nginx image
- **Backend** — FastAPI + SQLite. The API is a control plane: it stores tasks and launches one `python main.py` worker subprocess per running task (state shared only via env vars at spawn time)
- **Scraping** — `siakang-scrapling` (pure HTTP) for grades; Playwright Chromium exclusively for KRS
- **Notifications** — Telegram Bot API & WhatsApp (WAHA)

## Quick Start (Docker)

```bash
git clone https://github.com/mohfer/monitoring-akademik-siakang
cd monitoring-akademik-siakang
cp .env.example .env   # configure TELEGRAM_TOKEN / WAHA_* / APP_PIN
docker compose up -d --build
```

Open http://localhost:3000 and enter your `APP_PIN` (default: `1234`).

> [!NOTE]
> The backend runs as a non-root user (UID 1000) and fixes ownership of `./data` on startup, so persisted logs/db/scraped-data on the host are owned by UID 1000. Each active **KRS** task launches its own Chromium instance (~150–300 MB RAM) — mind server capacity; grade tasks launch no browser.

### Environment variables

| Variable | Default | Description |
|---|---|---|
| `TELEGRAM_TOKEN` | `""` | Telegram bot token (at least one of Telegram/WAHA required) |
| `WAHA_BASE_URL` | `http://localhost:5000` | WAHA server URL — WAHA is an external service, see [its docs](https://waha.devlike.pro/) |
| `WAHA_SESSION` | `default` | WAHA session name |
| `WAHA_API_KEY` | `secretkey` | WAHA API key, if your server uses authentication |
| `APP_PIN` | `1234` | 4-digit dashboard PIN — change this |
| `FRONTEND_PORT` / `BACKEND_PORT` | `3000` / `8000` | Host ports |
| `CORS_ORIGINS` | `*` | Comma-separated allowed origins; `*` disables credentialed requests |

## Manual Installation (Development)

Prerequisites: [uv](https://docs.astral.sh/uv/) (manages Python 3.11+) and Node.js 20+.

```bash
cp .env.example .env
uv sync
uv run playwright install chromium   # KRS monitor only — grades use pure HTTP
uv run uvicorn server.main:app --reload --port 8000
```

```bash
cd frontend
pnpm install
pnpm run dev
```

```bash
uv run pytest   # backend API + worker unit tests
```

## Usage

1. Open the dashboard and enter the 4-digit `APP_PIN`. You stay logged in until **Logout**.
2. Click **"+ New Task"**, pick **Grades** or **KRS (Plans)**, and enter your Siakang login (NIM & password).
3. Set notifications: Telegram **Chat ID**, and/or WhatsApp number (`62812xxx`) or Group ID (`123...@g.us` — find yours in the [WAHA docs](https://waha.devlike.pro/swagger/#/%F0%9F%91%A5%20Groups/GroupsController_getGroups)).
4. Configure:
   - **Grades** — click "Fetch" Semesters and select the active semester.
   - **KRS** — enter target course names, one per line.
5. Save & click **Start**. Use the trash icon (Logs modal) to clear old logs, or the reset icon (Data modal) to clear scraped-data cache so notifications re-trigger.

## Disclaimer

Grade monitoring fetches study results over pure HTTP via `siakang-scrapling`; KRS monitoring uses headless Chromium because it replays Livewire requests inside the page to carry cookies through Cloudflare. Siakang site changes may affect functionality — use reasonable monitoring intervals (default 300s) to avoid overloading the campus server.
