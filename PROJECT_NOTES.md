# Project notes – Digonto Notes

## Status
- 1.0.0 (22 Dec 2026): first version - notes (Markdown files, checklists, pictures, notebooks, pin, colour, search,
  trash, PDF export, import), password vault (scrypt + AES-256-GCM, 2FA codes, generator, strength, reused check,
  CSV import/export from browsers and Bitwarden, auto-lock 5 min, clipboard clear 30 s).
- Tests: `tests/test_notes.py` (store, vault, tamper detection, RFC 6238 test values, imports) - runs in the release
  workflow before the installers are built.

## Decisions
- Plain Markdown files instead of a database: the user owns the notes and Digonto Sync syncs them as files.
- The vault is one file next to the notes: it syncs too, and stays encrypted everywhere.
- Checklists are GitHub-style task lists (`- [ ]` / `- [x]`), read and written by Qt's Markdown support.
