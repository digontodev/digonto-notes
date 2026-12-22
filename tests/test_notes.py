"""Notes on disk + the encrypted vault + 2FA codes (RFC 6238 test values)."""
import base64
import hashlib
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from noteskit import store, vault  # noqa: E402

d = tempfile.mkdtemp()
s = store.Store(os.path.join(d, "Notes"))
n = s.new_note("Shopping list", text="# Shopping list\n\n- [ ] milk\n- [x] bread\n")
assert n.title == "Shopping list" and "milk" in n.read()
s.add_notebook("Work")
w = s.new_note("Meeting: 22/12", notebook="Work", text="Plan the release")
assert w.title == "Meeting 22 12" and w.notebook == "Work", (w.title, w.notebook)
assert s.notebooks() == ["Work"]
s.set_meta(w, pinned=True, colour="#D8456A")
assert s.notes()[0].key == w.key                       # pinned first
assert [x.title for x in s.search("release")] == ["Meeting 22 12"]
n2 = s.rename(n, "Groceries")
assert n2.title == "Groceries" and not os.path.exists(n.path)
w2 = s.move(w, "")
assert w2.notebook == "" and s.meta.get(w2.key, {}).get("pinned")
t = s.trash(n2)
assert len(s.notes(trash=True)) == 1 and all(x.title != "Groceries" for x in s.notes())
s.restore(t)
assert any(x.title == "Groceries" for x in s.notes())
dup = s.new_note("Groceries")
assert dup.title == "Groceries (2)"
p = s.save_media(b"\x89PNG fake")
assert os.path.isfile(p) and "_media" in p
assert all("_media" not in x.path for x in s.notes())

# vault
vp = os.path.join(d, "Notes", vault.FILE)
v = vault.Vault(vp)
try:
    v.create("short")
    raise SystemExit("short password accepted")
except ValueError:
    pass
v.create("correct horse battery")
e = v.add(title="Mail", username="me@example.org", password="Secr3t!pass", url="https://mail.example.org",
          totp="JBSWY3DPEHPK3PXP")
v.update(e["id"], password="N3w!password")
assert v.entries[0]["history"][0]["password"] == "Secr3t!pass"
v.save()
raw = open(vp, encoding="utf-8").read()
assert "Secr3t" not in raw and "me@example.org" not in raw and json.loads(raw)["magic"] == "digonto-vault"
if os.name != "nt":
    assert os.stat(vp).st_mode & 0o077 == 0
v2 = vault.Vault(vp)
try:
    v2.unlock("wrong password!")
    raise SystemExit("wrong password accepted")
except vault.WrongPassword:
    pass
v2.unlock("correct horse battery")
assert v2.entries[0]["password"] == "N3w!password" and v2.find("example")[0]["title"] == "Mail"
# a changed file is noticed
d2 = json.loads(raw)
ct = bytearray(base64.b64decode(d2["data"]))
ct[5] ^= 1
d2["data"] = base64.b64encode(bytes(ct)).decode()
bad = os.path.join(d, "bad.dgvault")
json.dump(d2, open(bad, "w"))
try:
    vault.Vault(bad).unlock("correct horse battery")
    raise SystemExit("damaged vault opened")
except vault.WrongPassword:
    pass
v2.change_password("correct horse battery", "another long one")
v3 = vault.Vault(vp)
v3.unlock("another long one")
assert len(v3.entries) == 1
# import: Chrome and Bitwarden CSV
chrome = "name,url,username,password,note\nGitHub,https://github.com/login,raz,pw1,\nBank,https://bank.de,raz,pw1,x\n"
assert v3.import_csv(chrome) == 2 and v3.import_csv(chrome) == 0
bw = ("folder,favorite,type,name,notes,fields,reprompt,login_uri,login_username,login_password,login_totp\n"
      "Work,,login,Jira,,,0,https://jira.example,raz,pw2,\n")
assert v3.import_csv(bw) == 1
assert "pw1" in v3.reused()
assert "Jira" in v3.export_csv()
# passwords
g = vault.generate(24)
assert len(g) == 24 and vault.strength(g)[0] >= 3
assert vault.strength("password")[0] == 0
assert vault.generate(18, words=True).count("-") >= 3
# 2FA: RFC 6238 test values (SHA-1, 8 digits)
secret = base64.b32encode(b"12345678901234567890").decode()
link = f"otpauth://totp/x?secret={secret}&digits=8"
for t, want in ((59, "94287082"), (1111111109, "07081804"), (1234567890, "89005924"), (2000000000, "69279037")):
    assert vault.totp(link, now=t)[0] == want, (t, vault.totp(link, now=t))
assert len(vault.totp("JBSWY3DPEHPK3PXP")[0]) == 6
print("notes + vault ok")
