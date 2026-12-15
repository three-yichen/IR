# Changelog

## 0.1.1

- Select and validate project, Windows/WSL, or backend Python environments before Codex runs.
- Add Retry tests for an existing patch without invoking Codex again.
- Normalize captured patch line endings to avoid CRLF/LF-only diffs.

## 0.1.0

- Version-keyed workspace indexing and file/function retrieval.
- A–E strategies with D Adaptive as the default.
- Isolated Codex repair with 480/600-second budgets, cancellation, events, and token accounting.
- Real configurable test execution, failure attribution, feedback retry, and adaptive supplemental retrieval.
- Native VS Code diff review, conflict-checked patch application, and safe rollback.
- Persistent search and repair history.
