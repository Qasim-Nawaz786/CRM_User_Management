# Evaluation

Westcrew Networks CRM is the `Frontend/` Next.js app and the `Backend/` FastAPI app. Records are in Neon schema `crm`. Sign-in is an opaque session cookie issued by FastAPI. The shared development password and Supabase Auth are no longer used.

## Implemented

- Email login, logout, invitations, and password reset. Sessions are opaque cookies. There is no shared development password and no public signup.
- CEO, Manager, and User permissions, enforced in FastAPI for records, lists, search, counts, updates, and files. The CEO can allow, deny, or let a manager delegate each department action. A denial overrides the role and any manager grant. The matrix is in `Backend/docs/PERMISSIONS.md`.
- Departments are the existing teams. IDs, memberships, managers, and announcements stay in place. The CEO can create a department, invite or transfer people, and appoint one manager.
- Attendance with UTC storage, Asia/Karachi display, overnight shifts, configurable rules, and the same calculation on the calendar, dashboard, and performance report.
- Leave requests with one saved decision when two reviewers act together.
- Candidates, private CVs, tasks, performance ratings, salary, announcements, and role dashboards whose counts open the matching filtered list.
- Salary net calculated on the server. Managers and users see only their own salary, including on profile summaries.
- One announcement id per publish. A repeated client key returns the same post. The feed follows the employee’s current department, and company posts stay visible.
- Optimistic versions on salary and performance, unique attendance, salary, and review rows, and an audit log that stores the actor, action, record, subject, department, and time.
- Migrations, a development seed, and a separate `crm_load` fixture.

## Checks

| Check | Result |
| --- | --- |
| Migrations on a clean `crm_test` schema | Applied at the start of the backend suite |
| `uv run pytest` in `Backend` | 24 passed in 489 seconds, including the new department, delegation, denial, transfer, and announcement tests. The five attendance-rule tests passed again after the month query was batched. |
| `npm run lint` in `Frontend` | Passed after the Attendance, department, and access screens |
| `npm run build` in `Frontend` | Passed, Next.js 16.5.1, including `/departments`, `/delegation`, and `/users/[id]/access` |
| Migration `002` on schema `crm` | Applied. It adds access grants, announcement client keys, and audit columns. No team or employee rows were rewritten. Sales and Support each already had one active manager. |
| Browser, Attendance | CEO card stays on Ayesha while Fatima is selected in the month calendar and list. Today is outlined. Overnight checkout shows the next date. Phone width has no horizontal page overflow. |
| Browser, CEO | Dashboard counts opened the scheduled-interview list. Fatima’s 9 December cell shows in 9:00 pm and out 10 December 6:00 am. Future 25 December shows Holiday. |
| Browser, Manager (Sara, Support) | No Settings link. Announcements omit the Sales stand-up. Interviews show only Maryam Shah. Opening Ali Hassan says she does not have access. Salary shows only her own PKR 180,000. |
| Browser, User (Usman, Sales) | No People, Interviews, or Settings links. Own salary PKR 95,000. A second check-in says he is already checked in and keeps the same time. Opening another profile is denied. |
| Browser, inactive account | CEO set Fatima to Inactive. Her login then said the account is inactive. She was set back to Active. |
| Browser, phone width | The Menu button opens and the user navigation stays limited to that role. |
| Duplicate attendance | API concurrency tests and both load runs reported zero duplicate rows. |
| Simultaneous leave decision | Covered by the API test, which keeps the first decision and tells the second reviewer the request was already processed. |

The development seed was applied again after the browser checks so the demo matches the documented starting data.

## Load

Environment: this machine, uvicorn, Neon pooled connection, schema `crm_load`, 101 employees and 100 tasks. A single `SELECT 1` on an open connection took about 230 ms.

First run, before batching: 100 workers for 120 seconds, pool size 20. 776 requests, about 5.2 per second. Unexpected error rate 55.0%. p95 was about 20 seconds, which is the client timeout. Duplicate attendance rows: 0.

Change: list counts and rows travel in one database round trip, the user dashboard batches its reads, and the load run uses a pool of 80.

Single request after that change, outside the crowd: task list 236 ms, user dashboard 713 ms, CEO dashboard 1,656 ms.

Second run: 100 workers for 90 seconds. 1,511 requests, 14.9 per second. Unexpected error rate 11.5%. Median latency was about 4.2 seconds for today’s attendance, 4.9 seconds for the dashboard, and 4.6 seconds for tasks. p95 was 12–15 seconds. Duplicate attendance rows: 0.

The 500 ms p95 target and the 1% error target were not met. The full 100-user, 10-minute run was not started: the 90-second and 120-second runs already showed the database slowing down when many requests run together, and a longer run would measure the same bottleneck. `uv run python scripts/load_test.py --users 100 --seconds 600` repeats the full duration.

### Attendance and dashboard, same machine, schema `crm`, 10 December 2026

Health reports database region `us-east-2`, API region `local`, one worker, and a pool maximum of 20. Pool wait on a quiet client was usually under 1 ms. One calendar response waited 1,356 ms for a connection while other requests were in flight. Permission checks for a role default were under 0.1 ms because the actor’s grants load with the signed-in employee. A CEO denial is the same in-memory check.

Before the extra batching, a single client measured: my attendance about 2.5 s (database 1.2–1.4 s), one month calendar about 2.5–2.6 s (database 1.4 s, 3.9 KB), CEO dashboard about 3.2 s (database 2.1 s, 3.0 KB).

After fetching the month in one pipeline, fetching only the signed-in day for the top card, and counting the CEO dashboard cards in one pipeline: my attendance about 1.9 s warm (database 0.7 s, 189 bytes), calendar about 2.1 s (database 0.9 s), dashboard about 2.6 s (database 1.4 s). The first request after login was in the same range. These are still above 500 ms because each database round trip to `us-east-2` is several hundred milliseconds from this machine.

Browser trace on the development Attendance page, CEO, December 2026: four distinct calls, started together — `/api/me`, `/api/attendance/mine`, `/api/attendance/today?page_size=100`, and one calendar request. React development mode issued each call twice. The calendar and the month list share that one calendar response. Useful card data arrived in about 1.9–3.8 s, and the slower duplicate finished near 4.6 s. Changing the person filter reloads only the calendar request. Check-in and check-out reload the signed-in card and, when that person is selected, the same month response.

The bottleneck is the distance to the Neon host plus limited capacity when about 80 queries run at once. One query is already about 230 ms, and a dashboard still needs the sign-in lookup plus two batched reads. Query batching removed the 20-second timeout pile-up from the first run, and it did not bring a 100-user crowd under 500 ms.

## Access editor and company dashboard

The earlier 24 passing tests covered the role matrix for salary and candidates, employee list scope, cross-team candidates and CV denial, salary privacy, task limits, announcement audience, rejection of a self role change, deactivation on the next request, dashboard card counts matching their filtered lists, leave review limits, invalid files, the rate limiter, and server-side net salary. The department tests covered creating a department, appointing a manager, delegating attendance viewing without attendance correction, an outsider denial, one announcement id, a transfer, manager replacement, and the Support department already having Sara Malik. Those tests did not cover the module editor, saving several switches together, independent People actions, protection of the last CEO, or the company snapshot, department table, and month summary.

What was added:

- People → Manage access. The CEO chooses CEO, Manager, or User, the department where one applies, and a module. Each action is one row with a plain-English label, its scope, and an On/Off switch. A separate Can delegate switch appears for a manager. The row says whether the current value is the role default or a CEO override, and Reset to role default clears an override. Unsaved edits stay when the module changes. A role change previews the actions the person would gain or lose. Saving applies the role and the switches together. The only active CEO cannot be given another role.
- People actions can be turned on independently: view profiles, invite, add an existing employee by email, edit a name, edit contact details, and remove from the department. Remove keeps the account and history. Deactivation stays a separate CEO action. Adding by email does not list the company directory. The same split covers attendance, leave, interviews, tasks, performance, and announcements. Salary stays private.
- Migration `003` lets a User have no department. A Manager still needs one, and the CEO still has none. It was applied to schema `crm`.
- The CEO dashboard keeps the seven cards and their links. Below them: a short company snapshot, a department table that includes people with no department, and a This month panel. Interview completion is not stored as its own status, so the panel says “Interviews scheduled this month.” Dates use Asia/Karachi. The company reads were folded into the dashboard’s existing query pipeline.

Checks after those changes:

| Check | Result |
| --- | --- |
| `uv run pytest` | 29 passed in 570 seconds. That process loaded the dashboard before the company reads were folded into the existing pipeline. |
| Access and dashboard tests after the fold | 5 passed in 147 seconds, including the Ahmed switches, last-CEO protection, account retention, and department totals matching the Active employees card. |
| Dashboard card counts after the fold | 1 passed in 78 seconds. |
| `npx eslint` on the changed screens | Passed. |
| Browser, CEO | Ahmed Khan was set to Manager of Support. View profiles and Edit employee name were On. Invite and Remove from department were Off. Reopening the editor showed the same settings, with Edit employee name marked as a CEO override. |
| Browser, Ahmed | He renamed Omar Farooq. Invite and Remove were not available, and both API calls returned 403. Opening Usman Ali said he does not have access. |
| Browser, revocation | While Ahmed stayed signed in, the CEO turned Edit employee name Off. Ahmed’s next save said he does not have access, and the name stayed Omar Farooq Khan until the CEO restored Omar Farooq. |
| Browser, delegation | Ahmed’s delegate list offered View attendance only. Correct attendance stayed off the list. |
| Seed afterwards | Sara Malik is Support manager again. Ahmed remains an active Support user created for this check. |

The company summary was measured on schema `crm` from this machine. Before it, a warm CEO dashboard was about 2.6 s (database about 1.4 s). With the summary in separate queries, the first request was 4.5 s (database 3.3 s) and warm requests were about 4.0–5.2 s (database about 2.9 s), while the full test suite was also using Neon. After folding those reads into the existing pipeline: first request 3.1 s (database 1.9 s); warm requests 3.1 s, 4.3 s, and 2.8 s (database 1.7 s on the last one). An empty database was not loaded. The quiet snapshot sentence is covered by a unit test, and the card reconciliation was checked on the seeded database.

Screenshots: `/tmp/cursor/screenshots/dashboard-desktop.png`, `dashboard-desktop-summary.png`, `dashboard-phone.png`, `access-desktop.png`, `access-desktop-actions.png`, and `access-phone.png`.

## Still needs a real service

- Company SMTP. Development writes invite and reset messages to the local mailbox. A company inbox was not used.
- Cloudflare R2. Uploads and signed downloads were tested with the local private adapter. An R2 URL cannot be re-checked when an account is deactivated, so it stays valid until the 60-second signature expires.
- The 10-minute, 100-user benchmark on a staging database closer to the application. Local timings above are not that run.
- Creating a second department named Support. Support already exists, with Sara Malik as manager and three active members. The automated workflow created Dispatch in `crm_test` instead of renaming or deleting Support.

## Assumptions

- A night-shift checkout closes the open check-in, so Monday 9:00 pm and Tuesday 6:00 am stay on Monday.
- Present today includes Present, Late, Half Day, and an open check-in.
- The CEO can read every announcement. Managers and users see company-wide announcements and their own team.
- Approved leave is left out of the attendance percentage unless the CEO turns that setting on.
- A task belongs to the month of its deadline.
- Seeded employees start without a password. The first CEO password is set with `python -m app.bootstrap` and is not stored in this file.
