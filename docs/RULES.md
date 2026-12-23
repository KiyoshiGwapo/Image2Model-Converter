# RULES

Permanent working rules for people and AI agents. The user sets them.

## Working rules

1. **Temporary files stay inside the project, in `Temporary Files/`.** (user, 2026-12-23)
   - When developing or building, never create temporary files outside this project folder: not in the
     system temp folder, not in `/tmp`, not in an agent scratchpad.
   - This covers helper scripts, test output, screenshots, logs, downloads, extracted archives and
     environments made only for a test.
   - Tools that choose their own temp folder must be pointed here. For pytest use
     `--basetemp="Temporary Files/pytest"`.
   - The folder is in `.gitignore`; only its `.gitkeep` is in git.
   - Delete your own temporary files when the work is done. Do not delete files there that you did not
     make.
2. **Nothing else outside the project folder without permission.** Ask first and say what, which path
   and why.
3. **Never read secrets.** Do not open `.env`. Use the names in `.env.example`. Never write a real key
   into code, docs, tests or logs.
4. **`storage/` is the user's data.** Changing or deleting files there needs permission for that one
   action. Tests use a temporary storage folder (see the `storage` fixture in the tests).
5. **No commit and no push unless the user asks.** No AI attribution lines in commit messages.
   - **Never list Copilot or another AI as a co-author or contributor.** (user, 2026-12-23) Before every
     push, look at the messages of the new commits. Remove lines such as `Co-authored-by: Copilot` and
     "Generated with ...".
6. **Never change the uploaded original.** The app keeps its bytes as they arrived; work on a copy.
7. **Be honest about estimates.** One photo cannot show real depth, hidden sides or real sizes. Keep
   the notes in the screens and in the records.
8. **No automatic downloads of AI models.** They are large; the user installs them.
9. **A save must never lose a saved project.** Build the new folder first, then swap.
10. **Ask before using an MCP.** (user, 2026-12-23) Before the first MCP call of a task, tell the user
    which MCP, what for and which sites or files it touches, and wait for a yes. This covers every MCP
    server, also Playwright for browser checks. A yes is for that task only. Without a yes, use normal
    tools and say what was not checked.

Where they come from: rules 1 and 10 and the co-author part of rule 5 are the user's
instructions of 2026-12-23. Rules 2 to 5 come from the
user's docs skill. Rules 6 to 9 describe how the code works.

External systems: the app calls none. If one is added, treat it as read-only until the user says
otherwise.

## Process

1. Brainstorm: agree on what is needed.
2. Spec: write down the behaviour and the limits (`docs/superpowers/specs/`).
3. Plan: list the files and the tests (`docs/superpowers/plans/`).
4. Implement: write the test first, then the code.
5. Verify: run the full suite, and look at the screen when the UI changed. Say what was not checked.
6. Docs: update TASKS, MEMORY and every doc that the change touches, in the same change.

A task is closed only when the user says so.

## Style

- Dates are absolute: `2026-12-23`, never "today" or "yesterday".
- Code, comments and screen texts use short, plain English sentences.
- Spelling is British where it already is: `colour`, `analyse`. The URL is `/analyze`.
- Python: type hints, a docstring on modules and public functions,
  `from __future__ import annotations`.
- JavaScript: ES modules, no framework, no build step.
