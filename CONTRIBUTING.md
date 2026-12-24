# Contributing

Start with a local environment and the test command in README. Run `ruff check .` and `ruff format .` for Python and use Prettier for web assets if available. Open a focused pull request explaining the student workflow and any data sent off-device.

For new campus formats, add an anonymized, synthetic fixture and cover time parsing, weekends, alternating labs and malformed input. Keep the review step. New LMS adapters should fetch read-only data, use school-approved authorization, preserve the last good snapshot on partial failure and avoid logging credentials.

Before submitting, try these workflows with a throwaway `NORTIVATION_HOME` and no connected accounts.

1. Check that a new planner has no tasks or classes. Switch between week and agenda. Check Monday through Sunday at desktop and mobile widths.
2. Import the example CSV, verify the alternate Saturday lab and skip a date. Refresh the page and export a calendar.
3. Add a task due tomorrow, reload and check for one reminder. Time it, reload, pause and resume. Check the history, then complete, reopen and edit the task.
4. Check the study prompt for numbered tasks only. Exercise error handling with an invalid PDF.
5. Review staged files for credentials, private links, personal schedules, screenshots and databases. Use synthetic data in issues and tests.
