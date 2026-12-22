# Digonto Notes

Notes, checklists and an encrypted password vault — one free, offline app for Linux, Windows and macOS.
Part of the **Digonto** (দিগন্ত) programs · [digonto.dev](https://digonto.dev)

## Notes
- Notes with **checklists** (click a box to tick it), headings, lists, links and **pictures** (paste or drop them in)
- **Notebooks** (folders, also inside each other), **pin** and **colour** notes, fast **search**, a **trash**
- Every note is a plain **Markdown file** in a folder you choose (File › Notes folder). Nothing is locked in:
  open your notes with any editor. Put the folder into your **Digonto Sync** folder and every computer has them.
- Export a note as **PDF**, import Markdown / text files

## Passwords
- One encrypted vault file (`Passwords.dgvault`) next to your notes: **scrypt** + **AES-256-GCM**.
  Only your master password opens it — there is no back door, so keep it safe.
- **2FA codes** (TOTP) for each entry, **password generator**, strength check, "used more than once" check
- **Import** from Chrome / Edge / Brave, Firefox, Bitwarden, KeePassXC, 1Password (CSV)
- Copied passwords leave the clipboard after 30 seconds; the vault locks itself after 5 minutes without use

## Install
Download from [Releases](https://github.com/digontodev/digonto-notes/releases): `.deb` (Linux x64 / ARM),
`.exe` (Windows x64 / ARM), `.dmg` (Mac with Apple chip / Intel).

## Licence
AGPL-3.0-or-later. No account, no tracking, no internet needed.
