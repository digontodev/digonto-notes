# CONTEXT – Digonto Notes

> Read this first. Status, version and open work are in [PROJECT_NOTES.md](PROJECT_NOTES.md) and [TODO.md](TODO.md).

## What it is
**Digonto Notes** – notes, checklists and an encrypted password vault with 2FA codes.
One of the Digonto (দিগন্ত) programs by Razaur (GitHub org **digontodev**, site digonto.dev).
Free and open source (AGPL-3.0-or-later), fully offline: no account, no tracking.
Runs on DigontoOS, Ubuntu 24.04+ / Debian 13+, Windows 10/11 (x64 + ARM), macOS 11+ (Intel + Apple chip).

## Tech
- Python 3.12 + PySide6 (Qt 6) + cryptography. Entry point: `digonto_notes.py`.
- `noteskit/store.py`: notes = Markdown files in a folder; notebooks = sub-folders; `_media/` pictures;
  `.trash/`; `.digonto-notes.json` = pinned / colour.
- `noteskit/vault.py`: the vault (scrypt N=2^17 r=8 p=1 -> AES-256-GCM, JSON inside), TOTP (RFC 6238), CSV import.
- `digonto_frame.py`, `digonto_ui.py`: the shared Digonto look (copied from the other apps - keep them identical).
- `packaging/`: the shared installer builder; `.github/workflows/release.yml`: tests + installers for 6 systems.

## Rules
- Nothing is published without Razaur's OK. Work on a branch + pull request; release only when he asks.
- The master password is never stored or logged. Never weaken the vault format; a new format = new "version".
