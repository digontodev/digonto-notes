"""The password vault: one encrypted file (Passwords.dgvault) in your notes folder.

- Key from your master password with scrypt (N=2^17, r=8, p=1: slow on purpose against guessing), 32 bytes.
- Contents: JSON, encrypted with AES-256-GCM (authenticated: a changed or damaged file is noticed).
- Your master password is never stored. Forgotten = the vault cannot be opened (there is no back door).
- 2FA codes (TOTP, RFC 6238) for entries that have a 2FA secret.
"""
import base64
import csv
import hashlib
import hmac
import io
import json
import os
import secrets
import string
import struct
import time
import uuid

FILE = "Passwords.dgvault"
MAGIC = "digonto-vault"
N, R, P = 2 ** 17, 8, 1
FIELDS = ("title", "username", "password", "url", "totp", "notes", "folder")


class WrongPassword(Exception):
    pass


def _key(password, salt, n=N, r=R, p=P):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=256 * 1024 * 1024, dklen=32)


def _aes():
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM


class Vault:
    def __init__(self, path):
        self.path = path
        self.entries = []
        self._key = None
        self._salt = None
        self._kdf = (N, R, P)

    @property
    def exists(self):
        return os.path.isfile(self.path)

    @property
    def unlocked(self):
        return self._key is not None

    def create(self, password):
        if len(password) < 8:
            raise ValueError("The master password needs at least 8 characters.")
        self._salt = os.urandom(16)
        self._key = _key(password, self._salt)
        self.entries = []
        self.save()

    def unlock(self, password):
        with open(self.path, encoding="utf-8") as f:
            d = json.load(f)
        if d.get("magic") != MAGIC:
            raise ValueError("This is not a Digonto vault.")
        kdf = d["kdf"]
        salt = base64.b64decode(d["salt"])
        key = _key(password, salt, kdf["n"], kdf["r"], kdf["p"])
        try:
            plain = _aes()(key).decrypt(base64.b64decode(d["nonce"]), base64.b64decode(d["data"]), MAGIC.encode())
        except Exception as e:  # cryptography's InvalidTag
            raise WrongPassword("Wrong master password.") from e
        self._key, self._salt, self._kdf = key, salt, (kdf["n"], kdf["r"], kdf["p"])
        self.entries = json.loads(plain.decode("utf-8")).get("entries", [])

    def lock(self):
        self._key = None
        self.entries = []

    def save(self):
        if self._key is None:
            raise RuntimeError("The vault is locked.")
        nonce = os.urandom(12)
        data = json.dumps({"entries": self.entries}, ensure_ascii=False).encode("utf-8")
        ct = _aes()(self._key).encrypt(nonce, data, MAGIC.encode())
        d = {"magic": MAGIC, "version": 1, "kdf": {"name": "scrypt", "n": self._kdf[0], "r": self._kdf[1],
                                                    "p": self._kdf[2]},
             "salt": base64.b64encode(self._salt).decode(), "nonce": base64.b64encode(nonce).decode(),
             "data": base64.b64encode(ct).decode(), "saved": int(time.time())}
        tmp = self.path + ".part"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, self.path)

    def change_password(self, old, new):
        if len(new) < 8:
            raise ValueError("The master password needs at least 8 characters.")
        test = Vault(self.path)
        test.unlock(old)                         # raises WrongPassword
        self._salt = os.urandom(16)
        self._kdf = (N, R, P)
        self._key = _key(new, self._salt)
        self.save()

    # ---- entries
    def add(self, **kw):
        e = {k: kw.get(k, "") for k in FIELDS}
        e["id"] = uuid.uuid4().hex
        e["changed"] = int(time.time())
        self.entries.append(e)
        return e

    def update(self, eid, **kw):
        for e in self.entries:
            if e["id"] == eid:
                if "password" in kw and kw["password"] != e.get("password"):
                    hist = e.setdefault("history", [])
                    if e.get("password"):
                        hist.insert(0, {"password": e["password"], "until": int(time.time())})
                        del hist[10:]
                e.update({k: v for k, v in kw.items() if k in FIELDS})
                e["changed"] = int(time.time())
                return e
        return None

    def remove(self, eid):
        self.entries = [e for e in self.entries if e["id"] != eid]

    def find(self, words):
        words = [w.lower() for w in words.split() if w]
        out = []
        for e in self.entries:
            hay = " ".join(str(e.get(k, "")) for k in ("title", "username", "url", "notes", "folder")).lower()
            if all(w in hay for w in words):
                out.append(e)
        return sorted(out, key=lambda e: e.get("title", "").lower())

    def reused(self):
        """passwords used for more than one entry -> {password: [titles]}"""
        seen = {}
        for e in self.entries:
            if e.get("password"):
                seen.setdefault(e["password"], []).append(e.get("title") or e.get("url") or "?")
        return {p: t for p, t in seen.items() if len(t) > 1}

    # ---- import / export
    def import_csv(self, text):
        """Chrome / Edge / Brave, Firefox, Bitwarden, KeePassXC, 1Password (CSV) -> number of entries added"""
        rows = list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))
        n = 0
        have = {(e.get("url"), e.get("username"), e.get("password")) for e in self.entries}

        def g(r, *names):
            low = {k.lower().strip(): v for k, v in r.items() if k}
            for nm in names:
                if low.get(nm):
                    return low[nm].strip()
            return ""
        for r in rows:
            e = dict(title=g(r, "name", "title", "account"), username=g(r, "username", "login_username", "user name",
                                                                         "login"),
                     password=g(r, "password", "login_password"), url=g(r, "url", "login_uri", "website", "web site"),
                     totp=g(r, "login_totp", "totp", "one-time password", "otpauth"), notes=g(r, "note", "notes",
                                                                                            "extra"),
                     folder=g(r, "folder", "group", "vault"))
            if not (e["password"] or e["username"] or e["notes"]):
                continue
            if not e["title"]:
                e["title"] = host(e["url"]) or e["username"] or "Imported"
            k = (e["url"], e["username"], e["password"])
            if k in have:
                continue
            have.add(k)
            self.add(**e)
            n += 1
        return n

    def export_csv(self):
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["name", "url", "username", "password", "totp", "note", "folder"])
        for e in self.entries:
            w.writerow([e.get("title", ""), e.get("url", ""), e.get("username", ""), e.get("password", ""),
                        e.get("totp", ""), e.get("notes", ""), e.get("folder", "")])
        return out.getvalue()


def host(url):
    u = (url or "").strip()
    if "://" in u:
        u = u.split("://", 1)[1]
    return u.split("/", 1)[0].split("@")[-1]


# ---- passwords
def generate(length=20, digits=True, symbols=True, words=False):
    if words:                                    # easy to type: word-word-word-42
        syll = ["ba", "ko", "ri", "mu", "te", "na", "lo", "si", "da", "ve", "zu", "pe", "gi", "ra", "no", "ki"]
        parts = ["".join(secrets.choice(syll) for _ in range(3)).capitalize() for _ in range(max(3, length // 6))]
        return "-".join(parts) + "-" + str(secrets.randbelow(90) + 10)
    pool = string.ascii_letters + (string.digits if digits else "") + ("!#$%&*+-=?@_~" if symbols else "")
    while True:
        p = "".join(secrets.choice(pool) for _ in range(max(6, length)))
        if (not digits or any(c.isdigit() for c in p)) and (not symbols or any(not c.isalnum() for c in p)) \
                and any(c.islower() for c in p) and any(c.isupper() for c in p):
            return p


def strength(p):
    """0..4 and a word"""
    if not p:
        return 0, ""
    pool = 0
    pool += 26 if any(c.islower() for c in p) else 0
    pool += 26 if any(c.isupper() for c in p) else 0
    pool += 10 if any(c.isdigit() for c in p) else 0
    pool += 20 if any(not c.isalnum() for c in p) else 0
    import math
    bits = len(p) * math.log2(max(pool, 2))
    if p.lower() in ("password", "passwort", "123456", "12345678", "qwertz", "qwerty", "111111"):
        bits = 5
    s = 0 if bits < 36 else 1 if bits < 50 else 2 if bits < 65 else 3 if bits < 90 else 4
    return s, ["Very weak", "Weak", "OK", "Strong", "Very strong"][s]


# ---- 2FA codes (TOTP)
def totp_secret(text):
    """a 2FA secret (Base32) or an otpauth:// link -> (secret bytes, digits, period)"""
    t = (text or "").strip()
    digits, period = 6, 30
    if t.lower().startswith("otpauth://"):
        from urllib.parse import parse_qs, urlparse
        q = parse_qs(urlparse(t).query)
        t = q.get("secret", [""])[0]
        digits = int(q.get("digits", ["6"])[0])
        period = int(q.get("period", ["30"])[0])
    t = t.replace(" ", "").replace("-", "").upper()
    if not t:
        raise ValueError("no secret")
    t += "=" * (-len(t) % 8)
    return base64.b32decode(t), digits, period


def totp(text, now=None, algo=hashlib.sha1):
    key, digits, period = totp_secret(text)
    now = time.time() if now is None else now
    counter = int(now // period)
    mac = hmac.new(key, struct.pack(">Q", counter), algo).digest()
    off = mac[-1] & 0x0F
    code = (struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits), period - int(now % period)
