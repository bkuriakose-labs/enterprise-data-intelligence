# 0002: Claude through Claude Code, answers recorded once

Date: 2026-12-25. Status: accepted.

## Context

The system turns questions into SQL with a language model. The paid Claude API costs money per
call. The owner's Claude plan includes Claude Code, whose `claude -p` command can run the same
model from a script, drawing on the plan's normal usage limits. Anthropic's terms keep a plan
login for the owner's own individual use, so it must never answer other people's questions.

## Decision

- Claude Opus 5.5 runs through `claude -p` with no tools, a JSON schema for the answer, and no
  saved sessions, the same set-up as the industrial-ai-platform investigator.
- Each question is asked once and the full record is saved in the repo: the prompt's hash, every
  SQL attempt, the checks' verdicts and the answer.
- Tests, CI and the public demo replay the recordings. Nothing public calls Claude.

## Consequences

- No running cost, and every published number can be checked against the saved answers.
- The demo cannot take new questions. It says so.
- A full evaluation run uses a large share of plan usage, so runs are split across sessions.
- The model sits behind one small interface, so the paid API could replace it later.
