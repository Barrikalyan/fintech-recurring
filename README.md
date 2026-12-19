# fintech-recurring (Smart Fintech Agent)

AI-powered recurring payment and e-mandate management backend (FastAPI + PostgreSQL on Neon + SQLAlchemy 2.0 + Alembic + Psycopg 3).

## Local Setup

1. Activate the virtual environment and install backend dependencies:
   ```powershell
   .\venv\Scripts\Activate.ps1
   pip install -r backend\requirements.txt
   ```
2. Configure environment variables in `.env` (see `backend/.env.example` for required keys):
   - `DATABASE_URL` — pooled Neon URL (used by the running FastAPI app)
   - `DATABASE_URL_DIRECT` — direct non-pooled Neon URL (used by Alembic)
   - `DATABASE_URL_TEST` — separate Neon test branch URL (used only by `pytest`)
   - `ENV` — set to `dev` in local development (required by `seed_demo_data.py`)
   - `JWT_SECRET` — at least 32 characters (app refuses to start otherwise)
   - `CORS_ORIGINS`, `COOKIE_SECURE`, `COOKIE_SAMESITE`, `DEMO_USER_PASSWORD`

See [backend/docs/AUTH.md](backend/docs/AUTH.md) for authentication endpoints, cookie/refresh rules, and route protection (`Depends(get_current_user)`).

## Running the API (`/health`)

```powershell
cd backend
..\venv\Scripts\uvicorn.exe app.main:app --reload
```

## Alembic Migration Commands

Run from `backend/` (uses `DATABASE_URL_DIRECT` automatically):

- **Generate a migration** (after model changes):
  ```powershell
  ..\venv\Scripts\alembic.exe revision --autogenerate -m "describe change"
  ```
- **Upgrade to head**:
  ```powershell
  ..\venv\Scripts\alembic.exe upgrade head
  ```
- **Downgrade one step**:
  ```powershell
  ..\venv\Scripts\alembic.exe downgrade -1
  ```
- **Show current revision**:
  ```powershell
  ..\venv\Scripts\alembic.exe current
  ```

### Team Migration Ownership Rule

> [!IMPORTANT]
> Migrations are authored and maintained by the backend DB owner only. Teammates should send model change proposals to the DB owner rather than creating parallel migration heads. If multiple heads ever occur, resolve them with `alembic merge heads -m "merge migration heads"` before pushing.

## Seed Data & Tests

- **Seed synthetic 6-month dev data** (idempotent; requires `ENV=dev`):
  ```powershell
  cd backend
  ..\venv\Scripts\python.exe -m scripts.seed_demo_data
  ```
  See [backend/docs/DEMO_CREDENTIALS.md](backend/docs/DEMO_CREDENTIALS.md) and [backend/docs/DB_SCHEMA.md](backend/docs/DB_SCHEMA.md).

- **Run tests** (requires `DATABASE_URL_TEST` pointing to a separate Neon branch):
  ```powershell
  cd backend
  ..\venv\Scripts\pytest.exe -v
  ```
