# Turbo Poker Tracker

Turbo Poker Tracker is a FastAPI + PostgreSQL poker tracking app with a server-rendered Jinja2 interface, HTMX interactions, and JWT-backed browser authentication via HTTP-only cookies.

The app can also participate in the household dashboard shared-auth flow while
remaining directly reachable at its own URL. During compatibility mode, the
existing local login continues to work and dashboard-authenticated users can be
linked into the same poker data.

## Local Development

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .[dev]
uvicorn app.main:app --reload
```

If Postgres is running outside Docker on the Pi, change the host in `DATABASE_URL` from `db` to `localhost`.

## Docker

```bash
docker compose up -d --build
```

The app listens on `http://127.0.0.1:8000`.

## Admin Import / Export

Admins can export a full JSON snapshot from the admin screen and import it back later.

- Passwords, password hashes, JWT secrets, and cookies are never included in exports.
- Imported users are matched by email and assigned the server-side `IMPORT_DEFAULT_PASSWORD`.
- Admin flags are preserved across export and import.
- Imported users have their poker data refreshed from the file; users not present in the file are left alone.

## Linting

```bash
ruff check .
ruff format .
```
