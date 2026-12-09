# Manual setup: Google sign-in and Gemini

These are the two Phase 1–2 checks in the [implementation checklist](IMPLEMENTATION_PLAN.md) that need your own credentials. Everything else in those phases is automated and covered by CI.

Both values go in `Backend/.env` (copy it from `Backend/.env.example` if you haven't already). Never put either key in the frontend or commit it.

Before you start, make sure the app runs locally: `docker compose up --build`, or the native steps in the [README](../README.md).

---

## 1. Google sign-in

### Create the OAuth client

1. Open [Google Cloud Console](https://console.cloud.google.com/) and create (or select) a project, for example `audit-copilot-local`.
2. Go to **APIs & Services → OAuth consent screen** (shown as **Google Auth Platform → Branding / Audience** in newer consoles).
   - User type: **External**.
   - App name: `Audit Copilot (local)`, and your email as the support and developer contact.
   - Scopes: keep the defaults `openid`, `email` and `profile`. No sensitive scopes are needed.
   - Under **Test users**, add every Google account you'll sign in with. While the app is in Testing, only these accounts can sign in.
3. Go to **APIs & Services → Credentials → Create credentials → OAuth client ID**.
   - Application type: **Web application**.
   - Authorized JavaScript origins: `http://localhost:3000` and `http://localhost:5000`.
   - Authorized redirect URI: `http://localhost:5000/api/auth/google/callback` (it must match exactly, with no trailing slash).
4. Copy the **Client ID** and **Client secret**.

### Configure the backend

5. In `Backend/.env`, set:

   ```dotenv
   GOOGLE_CLIENT_ID=<client id>.apps.googleusercontent.com
   GOOGLE_CLIENT_SECRET=<client secret>
   GOOGLE_CALLBACK_URL=http://localhost:5000/api/auth/google/callback
   ```

6. Restart the backend (`docker compose restart backend`, or stop and rerun `runserver`).
7. Check the config: `GET http://localhost:5000/api/auth/google` should redirect to Google instead of returning a "not configured" error.

### Test the flows

Open the app at `http://localhost:3000`. Use `localhost`, not `127.0.0.1`, so the session cookies match.

8. **New account:** on `/login`, click the Google button and pick a test user who has no account yet. Expect to land on the dashboard. Then open `/profile` and confirm the name, email and avatar came from Google. `/security` should say you're using Google OAuth to sign in.
9. **Sign out and back in** with the same Google account. Expect the same user, not a duplicate (an admin can confirm on `/admin/users`).
10. **Link:** sign in with a local email/password account, go to `/profile`, use the Google account section to link, and choose a Google account with the **same verified email**. Expect the section to show the account as linked. Then sign out and sign in with Google: you should get the same local account.
11. **Mismatch deny case:** try linking a Google account that is already linked to a different user. Expect a clear error and no change to either account.
12. **Unlink:** on `/profile`, click unlink in the Google account section. Expect it to show not linked, and password sign-in still works.
13. **Sessions:** on `/security`, confirm the Google sign-in appears in the active sessions list, revoke one other session, and confirm that browser is signed out on its next request.

### Record the result

14. In `docs/IMPLEMENTATION_PLAN.md`, tick *"Exercise Google sign-in and linking live"* and note the date and which steps passed. If any step failed, note the error message shown and the backend console output.

**Troubleshooting**

- `redirect_uri_mismatch`: the redirect URI in Google Console doesn't exactly match `GOOGLE_CALLBACK_URL`.
- `access_denied` / "app not verified": the Google account isn't in the consent screen's test users list.
- The popup closes but you stay signed out: you opened the app on `127.0.0.1`, or the browser is blocking third-party cookies for localhost. Use `http://localhost:3000`.

---

## 2. Gemini test call

### Get a key

1. Open [Google AI Studio](https://aistudio.google.com/apikey) and sign in.
2. Click **Create API key**. Choose an existing Google Cloud project (the one above is fine) or let AI Studio create one. The free tier is enough. Don't enable billing for this check.
3. Copy the key.

### Configure the backend

4. In `Backend/.env`, set:

   ```dotenv
   GEMINI_API_KEY=<your key>
   GEMINI_MODEL=gemini-3.5-flash-lite
   GEMINI_TIMEOUT_SECONDS=30
   ```

   If AI Studio lists a different current Flash-Lite model name for your account, use that value for `GEMINI_MODEL`.

### Run the smoke test

5. Run the command from `Backend/`:

   - Docker: `docker compose exec backend python manage.py gemini_smoke`
   - Native: `uv run python manage.py gemini_smoke`

   It sends one fictional, already-masked duplicate-payment finding (nothing from your database), asks for a structured JSON verdict, and checks the response.

6. Expected output:

   ```text
   Model:   gemini-3.5-flash-lite
   Latency: 900 ms
   Output:  { "verdict": "violation", "clause_id": "4.2", "quote": "Each invoice may be paid only once.", ... }
   Quote matches the clause text: yes
   Gemini smoke test passed.
   ```

   The exact latency, reasoning text and verdict will differ. What matters is valid JSON with all four fields.

7. **Fallback check:** remove `GEMINI_API_KEY` (or leave it empty), restart, and rerun the command. Expect `AI disabled: GEMINI_API_KEY is not set. Audit features still work.` and exit code 0. CI already covers this case automatically.

### Record the result

8. In `docs/IMPLEMENTATION_PLAN.md`, tick the Gemini smoke item and note the date, the model name and the latency it printed.

**Troubleshooting**

- `Gemini quota_exceeded: 429`: you hit the free-tier rate limit. Wait a minute and retry.
- `Gemini unavailable: 404`: the model name is wrong for your key. Check the models listed in AI Studio and update `GEMINI_MODEL`.
- `Gemini unavailable: 400/403 API key not valid`: the key was copied incorrectly or belongs to a deleted project.
- Timeout: check your internet connection, or raise `GEMINI_TIMEOUT_SECONDS`.
