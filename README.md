# Northweek

**[Download Northweek ZIP](https://github.com/Daniel-Chen-The-Creator/Northweek/archive/refs/heads/main.zip)** · [中文指南](README.zh-CN.md)

A personal, local-first student planner for Canadian campuses. Import a weekly ACORN timetable, see classes Monday through Sunday, and track coursework from Quercus or another Canvas installation.

Northweek runs on one trusted computer with one student profile and one active term. It includes an English web interface, week and agenda views, a deadline strip, local checklists, a task stopwatch with editable study history, calendar export and optional study planning. No hosted backend, analytics, account or JavaScript build step is required for the core planner.

## Quick start

Use Python 3.11–3.13 and a current browser. Extract the project to a private, stable folder. Double-click `start.cmd` on Windows or `Northweek.command` on macOS if your copy is executable. If your Mac cannot open the launcher, open Terminal, type `cd ` with a space, drag the extracted folder into Terminal, press Return, then type `sh start.sh`. First launch requires internet access to install Python packages. The browser opens when the local server is ready in an interactive terminal. Use the commands below to start it from the project folder.

| System | Command |
| --- | --- |
| macOS or Linux | `sh start.sh` |
| Windows with Python launcher | `.\start.cmd` |

The first launch creates `.venv` and installs the dependencies. Open [http://127.0.0.1:8765](http://127.0.0.1:8765) on this computer. Keep the server running for reminders. Stop with Ctrl+C. Use this exact address, including the IP and port. Launchers reuse the environment on later runs.

Manual setup on Unix works as follows. On Windows use `.venv\Scripts\python.exe` in place of `.venv/bin/python`.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py
```

## Your first week

Start with an empty calendar. Existing local data survives an update. To update a Git clone, stop the old server, run `git pull --ff-only` and restart the launcher.

- **Upload PDF** builds a draft timetable. Check dates and alternating labs, then save.
- In **Your courses** next to the calendar, select an imported course or add a name like “Robotics” with **+**. The pencil renames a custom course or project. **Remove** hides it from this list and keeps the classes, tasks and study history. Add the same name to restore it.
- In **Add an assignment**, choose the course or **Personal · no course**. Enter a name, check the deadline, estimate the hours and set a priority. Click **Add assignment** to see it on the calendar and in **Weekly to-do**. Choose **No deadline** to keep it in that week's list only. Select a personal task to edit it later. On narrow screens, use **Add assignment** above the calendar to jump to the form.
- **Weekly to-do** accepts a goal with just a name. Click a free time in the week grid to schedule a task. On a phone choose **+** next to a day. A study block and a deadline can be on different days. Select the task to edit or delete it.
- **Focus timer** counts up for general study or a selected task. The play icon beside each open task starts it directly. The clock includes time spent with the tab closed or the computer asleep. Pause before leaving. **Finish** ends the session. **History** lets you edit or delete each saved interval. Time is retained when you remove a task. Marking a task complete ends its active timer.
- **Sign in** is optional. One student uses one local database. Signing in verifies an identity on that computer. It does not lock the app, separate users, sync devices or authorize email or model usage.

Select the campus time zone in Settings before importing. The default is Toronto. Class times follow campus wall time. Deadlines represent instants and convert when you change zones.

## Plan a week on the calendar

1. Use the arrows beside **Weekly to-do** or choose any date under **Study plan → Starting**. The dashboard always shows the Monday–Sunday week containing that date. Click the week number or **Set term** to enter semester dates or jump to a saved term. The week containing the first teaching day is week 1. Reading weeks count. Only the active timetable supplies recurring classes. Northweek remembers earlier term dates when you import a later timetable.
2. Add a weekly goal or an assignment with a deadline. Click **Generate plan** above the calendar. This runs locally without a sign-in. It schedules open work for the selected week, using deadlines first and priority to break ties. It deducts tracked study time and upcoming fixed blocks. An unscheduled goal without an estimate gets an hour.
3. **Availability** sets a daily study window and separate limits for Monday through Sunday. Defaults are 08:00–22:00 and two hours a day. Set zero hours for a day off. Sessions last up to 60 minutes with a 15-minute gap before the next generated session. The planner skips classes, fixed tasks and past times. If work cannot fit, review the highlighted tasks, change availability or adjust deadlines.
4. Select a block to open the task and start its timer. **Regenerate plan** recalculates upcoming blocks for this week. **Availability → Clear upcoming study blocks** keeps your tasks, fixed times and history. Past weeks show saved plans when available. The app cannot reconstruct weeks you never planned. The arrow on the right folds the card.

The four totals above the plan follow the selected week. Planned time includes fixed and generated blocks. The separate **AI planner** tab offers optional ChatGPT advice for the next seven days.

## Import a term

1. Export the ACORN weekly timetable to a text-based PDF using your browser's print feature. Use one term per file, with English weekday headings and selectable course text. Uploads are limited to 6 MB and 8 PDF pages. Only open trusted documents.
2. Choose **Upload PDF → Choose file**. Review the parsed rows. The parser groups text by weekday and course coordinates. ACORN times from 1 to 7 without AM/PM are interpreted as afternoon or evening. Verify late classes, overlaps, rooms and sections. Scans, other universities' PDFs, exam lists and unusual layouts may need manual entry.
3. Confirm official teaching dates. The suggested dates are broad month boundaries. Enter holidays and reading days using comma-separated dates such as `2027-02-15, 2027-02-16`. Week 1 begins on the Monday containing your first date. Pick weeks 1, 3… or 2, 4… for alternating classes. Skipped days do not renumber weeks.
4. Save and switch weeks to check the result. Click a class to edit the timetable. Click a weekday header for that day's classes and tasks. **Export .ics** creates a snapshot of class occurrences and open dated tasks. Import snapshots into a separate calendar to avoid duplicates. Export before replacing a term. Personal tasks survive replacement.

For other schools, use **Enter manually** or edit [examples/timetable.csv](examples/timetable.csv). Use UTF-8, the supplied headers, full English weekday names, 24-hour `HH:MM` and repeat values `1` for weekly, `2` for odd weeks, `3` for even weeks. Maximum 250 meetings. A day cannot span midnight.

## Connect coursework

**Most students can start with the feed.** In Quercus open Calendar → Calendar Feed. Copy the private iCalendar URL and paste it into Northweek Settings → Private calendar feed. It must point directly to a .ics file on your configured school's HTTPS origin. Treat it like a password. [U of T calendar guide](https://instructech.utm.utoronto.ca/instructor/quercus/communicate/calendar)

For another Canvas school, copy `.env.example` to `.env`, set `CANVAS_BASE` to the school's HTTPS origin, and restart. For a different LMS, `CALENDAR_FEED` accepts a trusted direct HTTPS iCalendar URL in the local file. No redirect following, session cookies or interactive login are used for feeds. Avoid third-party short URLs. The form takes precedence over the environment feed.

Feed events become dated checklist entries using DTSTART. All-day items use 23:59 campus time. Meetings and exams may also appear. Recurring RRULE events, VTODO, undated work, submission status and items outside the school's feed window are unavailable. Removing an event from the source drops it from the synced checklist on the next successful refresh.

**Full Canvas API** requires a scoped OAuth developer key and the institution's approval of the loopback callback. See [Canvas OAuth](https://developerdocs.instructure.com/services/canvas/oauth2/file.oauth), [developer keys](https://developerdocs.instructure.com/services/canvas/oauth2/file.developer_keys) and [assignments](https://developerdocs.instructure.com/services/canvas/resources/assignments). Availability depends on the school. Never distribute a shared client secret or ask students for personal access tokens.

- Configure the redirect URI `http://127.0.0.1:8765/callback/canvas`.
- Request `url:GET|/api/v1/courses` and `url:GET|/api/v1/courses/:course_id/assignments`.
- Set `CANVAS_CLIENT_ID` and `CANVAS_CLIENT_SECRET` locally. Restart and choose **Settings → Connect Quercus / Canvas**.
- API mode takes precedence over a feed. It fetches active student courses and their visible published assignments with pagination and submission information. Marking an item complete in Northweek only changes the local record. The app never uploads work or edits Canvas. Disconnect removes the cached remote checklist and resumes any configured feed.

### Check a sync

In **Settings → Quercus / Canvas**, check the last successful sync, course count, assignment count and open items. Use **Sync now** after a change. Active courses appear in **Your courses** even if the instructor has not published an assignment. Dated work appears in the week of its deadline. Undated open assignments appear in the current week and carry over at the next successful sync. Check **Tasks** for other weeks.

Open a synced task to see the submission state reported by Canvas. Missing data shows as **Unknown**. Use **Save estimate & priority** to customize local planning, then generate a study plan. Local estimates and check marks survive refreshes while the item remains in the same account. They never submit work to school. Check **Tasks → Done** for completed records.

## How alerts work

The first successful sync establishes a baseline. After that, newly visible items and changed deadlines generate alerts. Every open dated item also triggers a reminder inside the final 72 hours, including on first import or recovery if still due. Each task, alert type and due timestamp is deduplicated locally. Check **Tasks → Today** for work due today. Earlier deadlines remain in Open until completed or removed by the source.

Northweek polls every 60 seconds by default after a sync completes. Set `SYNC_SECONDS` higher to match school policy. Failed syncs retain the previous data and back off. The page refreshes every 15 seconds. A local polling app cannot guarantee delivery at the exact publication instant. Feeds may be cached. Keep native school notifications enabled for urgent updates. Check LMS deadlines directly.

- The bell stores the latest 150 alerts. Desktop notifications require permission and an open page. A supported browser may group or delay them.
- Optional Gmail works while the server is awake even with the tab closed. Pending mail is batched and retried for up to a day while still relevant. An interrupted delivery can cause a duplicate. Reconnecting Gmail starts a fresh queue.
- Sleep, shutdown, network failure and expired grants can delay alerts. The scheduler checks for still-upcoming deadlines on restart. It cannot recover all missed publications.
- Optional macOS login startup is available after a successful interactive run. Put the project in a stable path such as `~/Projects/Northweek`. Stop the foreground server, then run `python3 mac_background.py install`. Remove with `python3 mac_background.py remove` before moving the folder, changing setup or returning to foreground use. This creates a per-user LaunchAgent. It does not wake the Mac. Run only one instance.

## Optional sign-in

- **Continue with ChatGPT** opens the official [open-source sign-in flow](https://developers.openai.com/siwc/token-sharing-open-source/sign-in). Approve Northweek if offered by your account. The app uses a loopback callback, requests identity scopes and checks the ID token. It saves a local profile, installation ID and registration for that account. No shared API key is included. The study planner below uses a separate Codex login or a copied prompt.
- **Set up Google sign-in** accepts a Google OAuth **Web application** client JSON on this computer. Create a client in [Google Cloud](https://console.cloud.google.com/auth/clients), configure the consent screen and add the account as a test user if necessary. Register both `http://127.0.0.1:8765/callback/google` and `http://127.0.0.1:8765/callback/gmail` as authorized redirect URIs. You can also set the two GOOGLE variables below. Click **Continue with Google**. This only requests identity and verified email.
- **My account → Sign out** clears the visible local identity. Gmail, Canvas, the local Codex CLI and their grants are independent. See [SECURITY.md](SECURITY.md) for storage and removal. Share only the public download link. Never distribute your configured folder or personal data directory.

## Gmail alerts

1. In your own [Google Cloud project](https://console.cloud.google.com/), enable the Gmail API. Configure the OAuth consent screen and add your own Google account as a test user if appropriate.
2. Create an OAuth **Web application** client with exact authorized redirect URI `http://127.0.0.1:8765/callback/gmail`. If you already imported the client above, skip this step. Otherwise put `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in the local `.env`. Never commit that file.
3. Restart and choose **Settings → Connect Gmail**. Grant identity, email and Gmail send permissions. Only the authenticated, verified address receives reminders. The app requests no inbox access. A Google Workspace administrator may restrict access. A testing grant may expire and need reconnecting.
4. To test delivery yourself, create a local task due tomorrow after connecting. Check the bell, your mailbox and any delivery error banner.

[Google OAuth web flow](https://developers.google.com/identity/protocols/oauth2/web-server) · [Gmail sending](https://developers.google.com/workspace/gmail/api/guides/sending)

## Study plan with your ChatGPT account

Install the latest official [Codex CLI](https://developers.openai.com/codex/cli/) with `npm install -g @openai/codex`, run `codex login` and choose **Sign in with ChatGPT**. Verify with `codex login status`. Restart Northweek from a terminal that can find the CLI. Your account and workspace must allow Codex. No OpenAI API key is needed for this workflow.

**AI planner → Ask ChatGPT** runs only on request. It uses a temporary directory, read-only sandbox, ephemeral execution, no shell tool or apps and ignores user config. The scheduling prompt contains the current time, seven days of class and task intervals, budget and up to 20 numbered deadlines. Task titles are mapped locally. Codex processes the prompt through your account, subject to account limits and provider settings. Review generated suggestions before using them. The plan stays in the page and never alters the calendar. **Copy prompt for ChatGPT** also works without CLI setup. Paste the prompt in ChatGPT manually.

[Account sign-in](https://developers.openai.com/codex/auth/) · [Non-interactive mode](https://developers.openai.com/codex/noninteractive/)

## Storage and development

Read [SECURITY.md](SECURITY.md) before distributing changes. This repository is suitable for a local installation, not an internet-facing multi-user service. GitHub Pages cannot run its Python backend.

```sh
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests -v
```

The public planner supports OAuth and feeds. [Canvas requires OAuth for multi-user API clients](https://developerdocs.instructure.com/services/canvas/oauth2/file.oauth). Never solicit personal tokens from students. A separate developer-only test path is off by default and restricted to the developer’s own account on the official Quercus host. See [developer testing boundaries](SECURITY.md#quercus-developer-testing).

Tests use a synthetic PDF, a temporary database and mock integrations. No live accounts are required. Keep test fixtures anonymous. See [CONTRIBUTING.md](CONTRIBUTING.md).

| Path | Responsibility |
| --- | --- |
| `run.py` and `northweek/app.py` | Loopback HTTP service, validation, OAuth callbacks and worker |
| `northweek/timetable.py` | ACORN text coordinates, CSV, recurrence and .ics export |
| `northweek/store.py` | SQLite transactions, sync reconciliation and notification queue |
| `northweek/connections.py` | Canvas, Gmail and iCalendar adapters |
| `northweek/planner.py` | Local scheduling, numbered prompts and optional Codex invocation |
| `northweek/web/` | Browser interface, icons, vector illustration and self-hosted font |

MIT for original code. Inter is included under the [SIL Open Font License](northweek/web/Inter-LICENSE.txt). Northweek is an independent project without university or vendor affiliation.
