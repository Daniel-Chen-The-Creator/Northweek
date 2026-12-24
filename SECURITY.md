# Trust boundary

Run one copy on a trusted personal computer. The server binds to 127.0.0.1 and checks the Host, API request header and browser Origin. OAuth callbacks check state and a short-lived HttpOnly cookie. This is not authentication against other local processes or operating-system users. Do not expose the service to a LAN, shared workstation, public proxy, tunnel or hosting platform.

Data lives in `~/.northweek/planner.sqlite3` by default. This includes class data, tasks, reminder history, optional private feed URL and OAuth credentials. The database and `.env` are not encrypted by the app. Use OS account protection, private file permissions and disk encryption. Keep backups private. Never put secrets in repository files, bug reports or browser screenshots. Avoid network-synced directories for these files.

- PDFs are parsed in memory. Use trusted files only. Size and page limits do not guarantee protection against malicious PDFs. Review parsed rows before saving.
- Use only the official HTTPS host for your own institution. Treat calendar URLs as credentials. Feeds must resolve directly without redirects. Environment settings and the locally installed Codex binary are trusted.
- Gmail sends titles, course labels and deadline times to the authenticated account only. Desktop notifications can show task titles on the lock screen. Study plans send time data to OpenAI only on request through Codex or your own paste. Review your institution's data rules before using connected features.
- Local disconnect discards stored credentials for that provider. Revoke grants on Google or Canvas separately. A configured fallback feed can resume after Canvas disconnect. Delete its local URL and remove any `CALENDAR_FEED` setting to stop it. To sign out of the shared local CLI, use `codex logout` only if you want to sign out there as well.
- To reset completely, remove any LaunchAgent, stop the server, revoke grants, clear site data, and remove your private data directory and local .env after saving any needed backups. This clears coursework and reminder history. A reset does not delete messages sent to Gmail or material already shared with other services.

Report security concerns privately to the repository maintainer. Include the affected version and a minimal synthetic example. Never include live account information.
