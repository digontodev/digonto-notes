"""Notes on disk: plain Markdown files in a folder you choose (put it in your Digonto Sync folder and every computer
has them). Sub-folders are notebooks. Pictures go next to the notes in _media/. Deleted notes go to .trash/.
Small extras (pinned, colour) are kept in .digonto-notes.json in the same folder.
"""
import json
import os
import re
import shutil
import time

META = ".digonto-notes.json"
TRASH = ".trash"
MEDIA = "_media"
SKIP = {TRASH, MEDIA, ".stversions", ".git"}
COLOURS = ["", "#D8456A", "#E0662A", "#D9A100", "#1E9E7A", "#1F6FD1", "#7B3FE4", "#8A8A8A"]


def default_folder():
    home = os.path.expanduser("~")
    for cand in (os.path.join(home, "Digonto Sync", "Notes"), os.path.join(home, "Digonto", "Sync", "Notes")):
        if os.path.isdir(os.path.dirname(cand)):
            return cand
    docs = os.path.join(home, "Documents")
    return os.path.join(docs if os.path.isdir(docs) else home, "Digonto Notes")


def safe_name(title):
    t = re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", title).strip().strip(".")
    t = re.sub(r"\s+", " ", t)[:80]
    return t or "Untitled"


class Note:
    def __init__(self, store, path):
        self.store = store
        self.path = path

    @property
    def title(self):
        return os.path.splitext(os.path.basename(self.path))[0]

    @property
    def notebook(self):
        rel = os.path.relpath(os.path.dirname(self.path), self.store.root)
        return "" if rel == "." else rel.replace(os.sep, "/")

    @property
    def key(self):
        return os.path.relpath(self.path, self.store.root).replace(os.sep, "/")

    @property
    def mtime(self):
        try:
            return os.path.getmtime(self.path)
        except OSError:
            return 0.0

    def read(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                return f.read()
        except (OSError, UnicodeDecodeError):
            return ""

    def write(self, text):
        tmp = self.path + ".part"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, self.path)

    def preview(self, n=110):
        body = self.read()
        lines = [ln.strip() for ln in body.splitlines() if ln.strip() and not ln.startswith("![")]
        if lines and lines[0].lstrip("# ").strip() == self.title:
            lines = lines[1:]
        txt = " ".join(re.sub(r"^[#>\-*+\d.\s]+|\[[ xX]\]\s*", "", ln) for ln in lines)
        txt = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", txt)              # pictures
        txt = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", txt)            # links -> their text
        txt = re.sub(r"(\*\*|__|\*|`|~~)", "", txt)
        return re.sub(r"\s+", " ", txt).strip()[:n]

    def meta(self):
        return self.store.meta.get(self.key, {})


class Store:
    def __init__(self, root):
        self.root = os.path.abspath(root)
        os.makedirs(self.root, exist_ok=True)
        self.meta = {}
        self._load_meta()

    # ---- meta (pinned, colour)
    def _load_meta(self):
        try:
            with open(os.path.join(self.root, META), encoding="utf-8") as f:
                self.meta = json.load(f) or {}
        except (OSError, ValueError):
            self.meta = {}

    def _save_meta(self):
        path = os.path.join(self.root, META)
        tmp = path + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.meta, f, indent=1, ensure_ascii=False)
        os.replace(tmp, path)

    def set_meta(self, note, **kw):
        m = dict(self.meta.get(note.key, {}))
        for k, v in kw.items():
            if v in (None, "", False):
                m.pop(k, None)
            else:
                m[k] = v
        if m:
            self.meta[note.key] = m
        else:
            self.meta.pop(note.key, None)
        self._save_meta()

    def _move_meta(self, old_key, new_key):
        if old_key in self.meta:
            self.meta[new_key] = self.meta.pop(old_key)
            self._save_meta()

    # ---- notebooks
    def notebooks(self):
        out = []
        for dirpath, dirs, _files in os.walk(self.root):
            dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith("."))
            rel = os.path.relpath(dirpath, self.root)
            if rel != ".":
                out.append(rel.replace(os.sep, "/"))
        return out

    def add_notebook(self, name):
        p = os.path.join(self.root, *safe_name(name).split("/"))
        os.makedirs(p, exist_ok=True)
        return os.path.relpath(p, self.root).replace(os.sep, "/")

    # ---- notes
    def notes(self, notebook=None, trash=False):
        """notebook None = all; '' = only the top folder"""
        base = os.path.join(self.root, TRASH) if trash else self.root
        out = []
        if not os.path.isdir(base):
            return out
        for dirpath, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if trash or (d not in SKIP and not d.startswith("."))]
            for fn in files:
                if fn.lower().endswith((".md", ".txt")) and not fn.startswith("."):
                    n = Note(self, os.path.join(dirpath, fn))
                    if notebook is None or trash or n.notebook == notebook:
                        out.append(n)
        out.sort(key=lambda n: (not n.meta().get("pinned"), -n.mtime))
        return out

    def _free(self, folder, title, ext=".md"):
        name = safe_name(title)
        p = os.path.join(folder, name + ext)
        k = 2
        while os.path.exists(p):
            p = os.path.join(folder, f"{name} ({k}){ext}")
            k += 1
        return p

    def new_note(self, title="New note", notebook="", text=None):
        folder = os.path.join(self.root, *notebook.split("/")) if notebook else self.root
        os.makedirs(folder, exist_ok=True)
        n = Note(self, self._free(folder, title))
        n.write(text if text is not None else "")
        return n

    def rename(self, note, title):
        if safe_name(title) == note.title:
            return note
        old = note.key
        new = self._free(os.path.dirname(note.path), title, os.path.splitext(note.path)[1] or ".md")
        os.replace(note.path, new)
        n = Note(self, new)
        self._move_meta(old, n.key)
        return n

    def move(self, note, notebook):
        folder = os.path.join(self.root, *notebook.split("/")) if notebook else self.root
        os.makedirs(folder, exist_ok=True)
        old = note.key
        new = self._free(folder, note.title, os.path.splitext(note.path)[1])
        os.replace(note.path, new)
        n = Note(self, new)
        self._move_meta(old, n.key)
        return n

    def trash(self, note):
        folder = os.path.join(self.root, TRASH)
        os.makedirs(folder, exist_ok=True)
        dest = self._free(folder, note.title, os.path.splitext(note.path)[1])
        os.replace(note.path, dest)
        self.meta.pop(note.key, None)
        self._save_meta()
        return Note(self, dest)

    def restore(self, note):
        dest = self._free(self.root, note.title, os.path.splitext(note.path)[1])
        os.replace(note.path, dest)
        return Note(self, dest)

    def empty_trash(self):
        shutil.rmtree(os.path.join(self.root, TRASH), ignore_errors=True)

    def search(self, words, notes=None):
        words = [w.lower() for w in words.split() if w]
        if not words:
            return notes if notes is not None else self.notes()
        out = []
        for n in notes if notes is not None else self.notes():
            hay = (n.title + "\n" + n.read()).lower()
            if all(w in hay for w in words):
                out.append(n)
        return out

    def save_media(self, data, ext="png"):
        """a picture for a note -> its path relative to the notes folder (Markdown link)"""
        import hashlib
        folder = os.path.join(self.root, MEDIA)
        os.makedirs(folder, exist_ok=True)
        name = hashlib.sha1(data).hexdigest()[:16] + "." + ext
        p = os.path.join(folder, name)
        if not os.path.exists(p):
            with open(p, "wb") as f:
                f.write(data)
        return p


def stamp(t):
    lt = time.localtime(t)
    now = time.localtime()
    if lt[:3] == now[:3]:
        return time.strftime("%H:%M", lt)
    if lt.tm_year == now.tm_year:
        return time.strftime("%d %b", lt)
    return time.strftime("%d.%m.%Y", lt)
