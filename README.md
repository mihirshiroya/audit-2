# Audit Copilot

Audit Copilot uses a React/Vite frontend and a Python Django REST Framework backend. The current backend provides account registration and sign-in, email and password flows, Google OAuth, session management, and role-based user administration. See the [implementation checklist](docs/IMPLEMENTATION_PLAN.md) for the audit features and Gemini milestones.

## Run locally

With Docker Compose, run `docker compose up --build` from the project root. It starts React at `http://localhost:3000`, Django at `http://localhost:5000`, and a PostgreSQL database for Django. Visit `/health` on the backend to check the database connection.

For native development with Python 3.12, [uv](https://docs.astral.sh/uv/) and Node 22, run the backend and frontend in separate terminals. Backend dependencies are declared in `Backend/pyproject.toml` and pinned in `Backend/uv.lock`.

```powershell
cd Backend
uv sync
uv run python manage.py migrate
uv run python manage.py runserver localhost:5000
```

```powershell
cd Frontend
npm ci
npm run dev
```

The backend requires PostgreSQL and refuses to start without a PostgreSQL `DATABASE_URL`. For native development, start only the database with `docker compose up -d db` (published on `localhost:5432`), then copy `Backend/.env.example` to `Backend/.env`; its default `DATABASE_URL` points at that database. The Compose image includes pgvector for the later policy-retrieval milestone. Use `localhost` for both frontend and backend so the browser can send local session cookies.

The database must use UTF8, because vendor names, policy text and evidence can be in any script. The Compose and CI databases are initialized with `--encoding=UTF8 --locale=C.UTF-8`, and every connection sets `client_encoding=UTF8`. With a native PostgreSQL install, create the cluster and database explicitly: `initdb -D <dir> -U audit --encoding=UTF8 --locale=C.UTF-8` (on Windows use `--locale=C`, which is still UTF8 with `--encoding=UTF8`), then `createdb -U audit -E UTF8 -T template0 audit_copilot`. `manage.py migrate` and `manage.py check --database default` fail with `common.E001` on a non-UTF8 database, `/health` returns 503 and reports `databaseEncoding`, and the test database is always created from `template0` with UTF8. Set `VITE_API_BASE_URL` if the frontend needs a different API URL.

To create a local administrator, run `manage.py createsuperuser`. To create demo accounts for Admin, Auditor, Risk Manager, and Business Owner, set `DEMO_PASSWORD` in the backend environment and run `manage.py seed_demo_users`. The fixed demo addresses use `@audit-copilot.test` and the command is limited to development settings.

The local email backend prints verification and reset links in the Django console. Configure the `EMAIL_*` values to use SMTP. For Google sign-in, configure `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, and register `http://localhost:5000/api/auth/google/callback` as the redirect URI in the Google OAuth client.

## Migrate existing Express accounts

1. Back up the old PostgreSQL database. Use a readable snapshot for the migration and a separate database for Django.
2. Apply the Django migrations. Set `LEGACY_DATABASE_URL` to the source snapshot and run `manage.py import_legacy_users` to check for conflicts.
3. Run `manage.py import_legacy_users --apply`. Repeating the import skips existing IDs. Legacy passwords are upgraded after a successful sign-in. A previously linked Google account must first present a verified email that matches the imported account, or be linked explicitly from an authenticated account.
4. Have migrated users sign in again. Send new verification and password-reset links as needed. Keep the original snapshot and prior Git revision available for rollback.

Core API URLs are `/api/auth` and `/api/users`. Browser clients fetch `/api/auth/csrf` with credentials and pass the returned `csrfToken` as `X-CSRFToken` for writes. User or service clients that use a bearer access token may authenticate without browser session cookies.

## Build and verify

- From `Backend`: `uv run ruff check .`, `uv run ruff format --check .`, `uv run python manage.py check`, `uv run python manage.py makemigrations --check --dry-run`, and `uv run pytest --cov`.
- Validate the API schema with `uv run python manage.py spectacular --validate --fail-on-warn --file openapi.yml`. In development, the schema is served at `/api/schema/` and Swagger UI at `/api/docs/`.
- With the Django development server listening on `localhost:5000`, run `npm run gen:api` from `Frontend` to regenerate `src/api/schema.d.ts` after an API change.
- From `Frontend`, run `npm run build`, `npm run lint` and `npm test`.
- For role-based browser tests, start the backend and run `seed_demo_users` with `DEMO_PASSWORD` set. In the frontend terminal, set the same `DEMO_PASSWORD`, run `npx playwright install chromium` once, then run `npm run test:e2e`. Playwright starts Vite when it is needed. Set `E2E_BROWSER_CHANNEL=chrome` to use an installed Chrome browser.
- GitHub Actions (`.github/workflows/ci.yml`) runs all of the above against PostgreSQL on every push to `main` and on pull requests.

Google sign-in and the Gemini smoke test need your own credentials. Follow [docs/SETUP.md](docs/SETUP.md).

`Backend/config` contains Django settings, project URLs, the `/api/v1` router, and HTTP configuration. `Backend/common` holds shared API pieces (pagination, OpenAPI helpers). `Backend/accounts` contains the user and session models, the role capability map (`permissions.py`), endpoint modules, migrations, management commands, and tests.
