# DNSC e-Clearance Hub

IT312 Integrative Programming and Technologies, Final Project (Track A).
Davao del Norte State College, 1st Semester, SY 2026-2027.

The Hub replaces paper clearance. It pulls the official student list from the Registrar API, imports the Library (XML) and Accounting (CSV) exports through a signed drop folder, decides CLEARED or HOLD per office and overall, and serves the result through a secured REST API and a web client with a signed QR clearance slip.

All data is synthetic. No real student records are used.

## What it does

- Pulls the master student list from the Registrar API (paging, retries on 503, handling of 400/401/404, timeouts, bad JSON).
- Verifies each drop-folder file against its HMAC-signed manifest. Tampered, unsigned or replayed files are rejected before any record is read.
- Maps the Library XML and Accounting CSV to one clearance schema. Every rejected record is written to a reject log with its reasons.
- Computes CLEARED or HOLD (with a reason) for four offices: registrar, library, accounting, student_affairs.
- Serves a secured REST API with three roles (student, staff, admin) and a web client with one view per role.
- Sets the clearance deadline in working days using the Nager.Date public holidays API (skips weekends and Philippine holidays).
- Issues a signed QR clearance slip that staff can verify through the API.
- Exports HOLD reports as CSV, JSON or XML, with optional masked student IDs.
- Keeps an audit log of every sign-off and hold (who, what, when).
- Runs the drop-folder import on a schedule and writes a daily "students on HOLD" summary.

## Requirements

- Python 3.12 or newer
- Windows PowerShell (commands below), or an equivalent shell
- Git

## Setup

```
git clone <repository-url>
cd eclearance-hub
python -m venv venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Create your own `.env` from the template and fill in the values:

```
copy .env.example .env
```

### Environment variables (names only; never commit real values)

| Name | Purpose |
|---|---|
| `REGISTRAR_API_KEY` | API key the Hub sends to the Registrar API |
| `REGISTRAR_BASE_URL` | Registrar API address, for example `http://127.0.0.1:8001/api/v1` |
| `HUB_HMAC_KEY` | Secret (at least 32 characters) that signs clearance slips |
| `MANIFEST_HMAC_KEY` | Secret used to verify the signed manifests of drop-folder files |
| `HUB_DB_PATH` | Optional. SQLite file path, defaults to `hub.db` |

Generate a strong secret with:

```
python -c "import secrets; print(secrets.token_hex(32))"
```

The instructor's starter files were signed with the public demo key written in `starter_kit/README.md`. To import those files, set `MANIFEST_HMAC_KEY` to that demo key in your own `.env`. A real deployment must use its own key.

## Run it

Use separate terminals (each with the venv activated).

**1. Mock Registrar API** (from the `starter_kit` folder):

```

cd "$env:USERPROFILE\Dropbox\PC\Desktop\eclearance-hub"
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
cd starter_kit
$env:REGISTRAR_API_KEY="my-dev-key"
python registrar_mock_api.py
```

**2. Load data.** Put the signed export files and their `.manifest.json` files in the `drop` folder at the project root, then run the automation script:

```
python -m hub.automation
```

Processed files move to `archive/`, rejected files (tampered, replayed, bad name) move to `rejected/`, reject details go to `logs/rejects.csv`, and a daily summary is written to `logs/hold_summary_<date>.csv`.

**3. Create users** (the password is typed at a hidden prompt):

```
python -m hub.create_user <username> student --student-id <2026-12345>
python -m hub.create_user <username> staff --office <registrar|library|accounting|student_affairs>
python -m hub.create_user <username> admin
```

**4. Start the Hub server:**

```
cd "$env:USERPROFILE\Dropbox\PC\Desktop\eclearance-hub"
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
python -m hub.app
```

Open `http://127.0.0.1:5000/` for the web client. The REST API lives under `/api/v1/`.

**5. Schedule the daily import** (Windows Task Scheduler, run once):

```
$root = "<full path to the project folder>"
$action = New-ScheduledTaskAction -Execute "$root\venv\Scripts\python.exe" -Argument "-m hub.automation" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At 6:00AM
Register-ScheduledTask -TaskName "eClearance Daily Import" -Action $action -Trigger $trigger
```

## Tests

```
cd "$env:USERPROFILE\Dropbox\PC\Desktop\eclearance-hub"
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
python -m pytest -v
```

The suite covers password hashing, token expiry, role-based access, SQL injection attempts, tampered and replayed files, the importers, the clearance rules, the deadline calculation, report exports and signed slips.

## REST API summary

All endpoints except `health` and `login` need the header `Authorization: Bearer <token>`.

| Method | Path | Who | Purpose |
|---|---|---|---|
| GET | `/api/v1/health` | anyone | Service check |
| POST | `/api/v1/login` | anyone | Exchange username and password for a token |
| POST | `/api/v1/logout` | logged in | End the session |
| GET | `/api/v1/me` | logged in | Current user and role |
| GET | `/api/v1/clearance/<student_id>` | student (own), staff, admin | Clearance per office and overall |
| POST | `/api/v1/clearance/<student_id>/<office>` | staff (own office), admin | Sign off or put a hold |
| GET | `/api/v1/holds` | staff (own office), admin | List students on HOLD |
| GET | `/api/v1/audit` | admin | Audit log of sign-offs and holds |
| GET | `/api/v1/deadline` | logged in | Deadline in working days |
| GET | `/api/v1/report` | staff (own office), admin | HOLD report as csv, json or xml (`masked=1` masks IDs) |
| GET | `/api/v1/slip/<student_id>` | student (own), staff, admin | Signed clearance slip (JSON or `format=png`) |
| POST | `/api/v1/slip/verify` | staff, admin | Verify a slip token |

## Security controls

- Passwords: salted PBKDF2-HMAC-SHA256, constant-time comparison, same error for a wrong user or password.
- Sessions: random tokens that expire after 60 minutes; only a SHA-256 of each token is stored.
- Role-based access on every endpoint, with checks that a student reads only their own record and staff change only their own office.
- Parameterized SQL queries only; allow-list validation of every API body, query parameter and imported file.
- Signed drop-folder files: HMAC manifest check, hash check, and one-time use of each manifest nonce (replay protection).
- Signed clearance slips (HMAC-SHA256, 72-hour expiry) that are also checked against the student's live status.
- Masked student IDs in slips and optional masked reports; CSV exports neutralize spreadsheet formula injection.
- Secrets live only in `.env`, which is excluded from Git.
- Safe error handling: users see short messages, details go to the log.

## Project layout

```
hub/            application code (API, importers, security, automation, reports, slips)
hub/static/     web client (calls only the REST API)
tests/          pytest suite
starter_kit/    untouched instructor files (mock Registrar API, sample exports, tamper test)
drop/           incoming signed files (created on first run)
archive/        processed files
rejected/       rejected files
logs/           reject log, automation log, daily HOLD summaries
```
