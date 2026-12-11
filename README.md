# Westcrew Networks CRM

Internal CRM for people, attendance, leave, interviews, tasks, performance, salary, and announcements. Outbound calling, lead management, and XFER tracking are out of scope.

The supported application is two folders:

- `Frontend/` — Next.js App Router, JavaScript, Tailwind CSS
- `Backend/` — FastAPI, Python 3.12, managed with uv

CRM records live in Neon PostgreSQL. Sign-in is handled by this API: Argon2id password hashes and opaque session cookies. Each protected request loads the employee’s current role, team, status, and grants from Neon. Profile photos and candidate CVs are private files. Without Cloudflare R2 credentials, the API stores them on local disk and still requires a short-lived signed URL.

The repository root keeps this guide, `.gitignore`, and `.env.example`. Application code, dependencies, and local uploads live only in `Frontend/` and `Backend/`. Profile photos and CVs are stored under `Backend/var/objects` when R2 is not configured.

## Local setup

Requirements: Node.js 20, uv, and a PostgreSQL database.

```bash
cd Backend
cp .env.example .env
# Put the Neon pooled URL in DATABASE_URL. Keep this file out of git.
uv sync
uv run python -m app.migrate
uv run python -m app.seed
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000

cd ../Frontend
cp .env.example .env.local
npm install
npm run dev
```

Open http://localhost:3000. If that port is already in use, start the frontend with `npm run dev -- --port 3001`, set `PUBLIC_APP_URL` to that origin, and include it in `ALLOWED_ORIGINS`. The browser calls `/api` on the Next.js origin. Next.js proxies those requests to `API_PROXY_URL` (default `http://127.0.0.1:8000`). There is no shared password and no public signup.

Development seed (not for production): 1 CEO, 2 managers, 5 users, 3 candidates, and 5 tasks, split across Sales and Support.

| Role | Name | Email | Department |
| --- | --- | --- | --- |
| CEO | Ayesha Rahman | ceo@westcrewnetworks.com | — |
| Manager | Bilal Ahmed | bilal@westcrewnetworks.com | Sales |
| Manager | Sara Malik | sara@westcrewnetworks.com | Support |
| User | Usman Ali | usman@westcrewnetworks.com | Sales |
| User | Hina Raza | hina@westcrewnetworks.com | Sales |
| User | Zain Iqbal | zain@westcrewnetworks.com | Sales |
| User | Omar Farooq | omar@westcrewnetworks.com | Support |
| User | Fatima Noor | fatima@westcrewnetworks.com | Support |

Seeded employees have no password. Set the first CEO password once, from the backend directory:

```bash
uv run python -m app.bootstrap --email ceo@westcrewnetworks.com
```

The command reads the password from the prompt and refuses to run again after any CEO already has a password. `python -m app.seed` refuses to run when `APP_ENV=production`. Other employees activate the profile they already have when someone with invite permission sends an invitation, or when they use a reset link.

## Environment variables

`Backend/.env.example` and `Frontend/.env.example` list every variable with placeholders. Keep Neon, SMTP, and R2 secrets on the server.

| Variable | Where | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | Backend | Neon URL for application traffic |
| `DB_SCHEMA` | Backend | `crm` for the app, `crm_test` for tests, `crm_load` for the load fixture |
| `APP_ENV` | Backend | `development`, `test`, or `production` |
| `FILE_SIGNING_SECRET` | Backend | HMAC key for local file URLs. Required in production |
| `PUBLIC_APP_URL` | Backend | Origin used in invite and reset links. HTTPS in production |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_TLS` | Backend | Outbound mail. Production requires `SMTP_HOST` |
| `MAILBOX_DIR` | Backend | Local `.eml` mailbox when `SMTP_HOST` is empty. Default `var/mailbox` |
| `SESSION_IDLE_MINUTES` | Backend | Idle session lifetime. Default 30 |
| `SESSION_ABSOLUTE_HOURS` | Backend | Maximum session lifetime. Default 12 |
| `AUTH_LOGIN_IP_LIMIT`, `AUTH_LOGIN_EMAIL_LIMIT`, `AUTH_LOGIN_WINDOW_SECONDS` | Backend | Shared login limits. Defaults 10 and 10 per 600 seconds |
| `AUTH_RECOVERY_IP_LIMIT`, `AUTH_RECOVERY_EMAIL_LIMIT`, `AUTH_RECOVERY_WINDOW_SECONDS` | Backend | Shared invite and reset limits. Defaults 5 and 5 per 900 seconds |
| `ALLOWED_ORIGINS` | Backend | Comma-separated browser origins |
| `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` | Backend | Private R2 bucket. Empty values use local disk |
| `LOCAL_STORAGE_DIR` | Backend | Local object directory |
| `API_PROXY_URL` | Frontend | FastAPI origin used by the Next.js rewrite. Not exposed to the browser |

## Sessions, invites, and recovery

The browser and the API share one origin in production. Next.js proxies `/api` to FastAPI, so the session cookie is first-party. The cookie name is `__Host-westcrew_session`. It is HttpOnly, Secure, SameSite=Lax, and limited to path `/`. A second cookie, `__Host-westcrew_csrf`, is readable by the page. State-changing requests send that value in `X-CSRF-Token`. The server stores only SHA-256 digests of the session token and the CSRF secret.

A session ends after 30 minutes without a request, or 12 hours after it was created, whichever comes first. The idle timer moves at most once a minute. Logout, password reset, and deactivation revoke the session. Turning the account back on does not restore it. The next protected request reads the employee’s current status and grants in the same query as the session check.

Invite links last 48 hours. Reset links last 1 hour. Each is single-use, stored as a digest, and bound to that employee and email. The recipient cannot choose a role or department. Two submissions of the same link can change the password at most once. Login and recovery failures use the same message for an unknown email, a wrong password, and an inactive account. Repeated attempts are counted in Postgres, so every API worker shares the limit.

Leave `SMTP_HOST` empty in development. The API writes `.eml` files under `MAILBOX_DIR` and does not log the message, the password, or the link. A host without a password is treated the same way in development, because it cannot authenticate. Set `PUBLIC_APP_URL` to the origin people open in the browser, including the port.

If the CEO loses the password:

```bash
cd Backend
uv run python -m app.recover_ceo --email ceo@westcrewnetworks.com
```

The command prints one reset URL on the terminal. It is not written to the application log. The link expires in one hour, works once, and revokes existing CEO sessions when the new password is saved. It only works for an active CEO.

## Neon and migrations

Use the pooled host (the hostname contains `-pooler`) for `DATABASE_URL`. The app opens a psycopg pool and sets `search_path` and `TimeZone=UTC` inside each transaction so PgBouncer transaction mode is safe.

Migrations use a direct connection when the host can be derived by removing `-pooler` from the hostname, then fall back to the pooled URL.

```bash
cd Backend
uv run python -m app.migrate
```

SQL files live in `Backend/migrations/`. Applying them creates the `crm` schema (or `DB_SCHEMA`) with constraints for one attendance row per employee and shift date, one salary row per employee and payroll month, one performance review per employee and month, and one active manager per team.

## Attendance defaults

The CEO can change these under Settings. The calendar, dashboard, and performance report share one calculation.

- Morning 09:00–17:00, evening 14:00–22:00, night 21:00–05:00
- Grace 15 minutes. A check-in after start plus grace is Late
- Worked time under 4 hours is Half Day
- Weekly offs are Saturday and Sunday
- Approved leave is excluded from the attendance percentage unless “count approved leave as present” is on
- Timestamps are stored in UTC and shown in Asia/Karachi
- A night-shift checkout closes the open check-in, so Monday 21:00 and Tuesday 06:00 belong to Monday
- Today is not marked absent until that employee’s cutoff (shift start plus grace) has passed
- A task belongs to the month of its deadline

The seed adds Quaid-e-Azam Day on 25 December of the current year.

## Cloudflare R2

Create a private bucket. Do not enable public access. Put the account id, access key, secret, and bucket name in `Backend/.env`.

The API allows JPEG, PNG, and WebP photos up to 5 MB, and PDF, DOC, and DOCX CVs up to 10 MB. It checks the file contents, writes a new object key first, and deletes that object if the database update fails. The previous photo or CV stays in place. Downloads are 60-second signed URLs issued only after the caller is allowed to see that specific file. An already issued R2 URL remains valid until it expires. Local signed downloads are checked again on every request.

## Permissions

`Backend/docs/PERMISSIONS.md` is the role matrix. FastAPI enforces it for records, lists, search, counts, updates, and files. Managers can read their own salary and cannot read anyone else’s. Users cannot open candidates or CVs.

## Checks

```bash
cd Backend && uv run pytest
cd Frontend && npm run lint && npm run build
```

Tests apply migrations to a clean `crm_test` schema and call the API over HTTP, including concurrent check-in, checkout, leave decisions, and salary or performance edits.

Load fixture, separate from the demo seed:

```bash
cd Backend
uv run python scripts/load_test.py --users 100 --seconds 600
```

It builds schema `crm_load`, then reports request rate, p95 latency, error rate, and duplicate attendance rows. A shorter run is useful while checking the script. The 100-user, 10-minute figure is the initial target.

## Deployment

- Set `APP_ENV=production`, `FILE_SIGNING_SECRET`, `SMTP_HOST`, an `https://` `PUBLIC_APP_URL`, and a real `ALLOWED_ORIGINS` list. Production hides API docs and refuses to start without those three secrets and settings.
- Run `python -m app.migrate` before starting new API processes. Do not run `python -m app.seed`. Set the first CEO password with `python -m app.bootstrap` on the server.
- Serve the API on a private port. Put TLS in front of the Next.js origin so the session cookie is sent only over HTTPS. `__Host-` cookies are accepted on `http://localhost` during development.
- Build the frontend with `npm run build` and serve it with `npm run start`, or the host’s Next.js adapter. Set `API_PROXY_URL` to the private API.
- Login and recovery attempts are rate limited in Postgres across workers. Other writes stay limited in each process: 60 per minute per IP and path. Auth routes use the database limit instead.

## Backup and restore

Dump and restore through the direct Neon host, not the pooler. Replace the placeholders with the direct connection string.

```bash
pg_dump "$DIRECT_DATABASE_URL" --schema=crm --format=custom --file=westcrew-crm.dump
pg_restore --dbname="$DIRECT_DATABASE_URL" --clean --if-exists westcrew-crm.dump
```

Confirm the restore in a scratch database before replacing a live schema. Object files in R2 or `LOCAL_STORAGE_DIR` are not inside the SQL dump. Copy the bucket or the local directory separately, and keep the object keys that the `files` table stores.































cursor report "The last full backend run was stopped. It was failing because this machine could not resolve the Neon database host, so those failures are not a problem in the authentication code.

The earlier complete run still stands: 49 tests passed. After tests were pinned to the local mailbox, the four authentication tests that had failed also passed." against this prompt that was in tripple strings:
""" Replace Supabase Auth in the existing Westcrew Networks CRM with self-hosted authentication in FastAPI. Implement the change, review the CRM’s security controls, fix confirmed defects, and verify the final revision.

Scope: authentication runs on our own server. Continue using Neon PostgreSQL for persistence, Cloudflare R2 for private files, Next.js for the frontend, and uv for the Python backend. Preserve existing employee UUIDs, profile links, department memberships, permissions, attendance, salary records, and audit history.

1. Inspect and migrate the existing authentication flow

- Trace login, logout, session verification, invites, password reset, development login, and every remaining Supabase dependency. Check whether any real accounts have already been linked before changing the schema.
- Use maintained Python libraries for password hashing, secure randomness, and cookie handling. Store Argon2id password hashes. Keep authentication credentials separate from employee profile responses.
- Remove the shared development-password login. Bootstrap the first CEO through a documented, one-time server-side setup command. Existing employees should activate their existing profile through a verified invitation or reset flow. Keep production free of shared passwords and public signup.
- Use versioned migrations. Verify the migration on a database copy, including an employee with salary history and a manager with delegated permissions. Remove obsolete Supabase configuration after the replacement passes its checks.

2. Implement login, sessions, invites, and recovery

- Serve the frontend and API under the same origin in production. Use HTTPS and an opaque session cookie with HttpOnly, Secure, an appropriate SameSite setting, and a restricted scope. Store only a digest of each session token server-side. Protect state-changing requests against CSRF.
- Implement login, logout, idle expiry, and absolute session expiry. Revoke sessions on password reset and account deactivation. Read current employee status and effective permissions on protected requests. Avoid adding a separate database round trip for every permission check.
- Keep employee invites limited to users with the existing invite permission and department scope. Bind each invite to the intended employee and email. An invite recipient must not be able to choose their own role or department.
- Use expiring, single-use invite and reset tokens, store only token digests, and consume them atomically. Two simultaneous submissions of the same link must produce at most one successful change.
- Send mail through configurable SMTP. Use a local test mailbox during development. Generate email links from the configured public app URL. Keep passwords, cookies, and invite/reset links out of logs.
- Use generic login and recovery messages and rate-limit repeated attempts across backend workers. Document session expiry, SMTP setup, secret configuration, and the CEO recovery procedure.

3. Review security and fix confirmed issues

- Review authentication code, API authorization, database queries, private-file access, production settings, dependencies, and secret handling. Use the existing permission matrix to check each role and sensitive action.
- Verify with synthetic CEO, Manager, User, and inactive accounts in an isolated test environment. Cover salary privacy, cross-department profile and CV access, manager delegation limits, CEO overrides, and next-request deactivation. Check direct API responses as well as the UI.
- Add tests for expired and reused recovery links, concurrent token consumption, logout and session expiry, revoked sessions after password reset, CSRF protection, and rate limits. When access is denied, assert that sensitive data is absent and the underlying record remains unchanged.
- For each confirmed defect, record the affected workflow, fix the underlying control, add a regression test, and rerun relevant checks. Use synthetic records and keep all security testing off production.

4. Prove the replacement works

- Demonstrate the full browser workflow: CEO invites Ahmed, Ahmed receives the test email, sets his password, logs in, resets his password, and signs in again. Confirm his old session and used reset link are rejected.
- While Ahmed is signed in, revoke one permission and then deactivate his account. Verify both changes on the next protected request.
- Run the complete backend suite, frontend lint, and production build on the final revision. Start both apps with Supabase configuration removed. Verify that login, invites, reset, and authenticated browsing make zero Supabase requests.
- Deliver a concise report listing findings, fixes, test results, and remaining gaps. Identify separately whether email delivery was verified in a local mailbox or a real company inbox, and whether private-file checks used local storage or live R2."""









Backend command: uv run uvicorn app.main:app --host 127.0.0.1 --port 800
Frontend command: npm run dev -- --port 3000