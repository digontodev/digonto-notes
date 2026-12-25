"""Digonto Notes - notes, checklists and an encrypted password vault. Plain Markdown files in a folder you choose
(put it in your Digonto Sync folder: every computer has the same notes). Works fully offline."""
try:
    from digonto_i18n import tr as _t
except ImportError:  # pragma: no cover
    def _t(s):
        return s

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from PySide6.QtCore import QBuffer, QByteArray, QEvent, QIODevice, QObject, QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QFont, QGuiApplication, QIcon, QImage, QKeySequence,
                           QPixmap, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument,
                           QTextListFormat)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QDialog, QFileDialog, QFormLayout,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
                               QMenu, QMessageBox, QPlainTextEdit, QPushButton, QSlider, QSplitter, QStackedWidget,
                               QTextEdit, QToolButton, QVBoxLayout, QWidget)

import digonto_ui as ui
from noteskit import __version__ as VERSION
from noteskit import store as st
from noteskit import vault as vt

APP_NAME = "Digonto Notes"
SLUG = "digonto-notes"
MD = QTextDocument.MarkdownDialectGitHub
LOCK_AFTER = 5 * 60          # the vault locks itself after 5 minutes without use
CLIP_CLEAR = 30              # a copied password leaves the clipboard after 30 seconds


def settings():
    return QSettings("Digonto", "Notes")


def dim(text):
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setStyleSheet("color:#B9A9CC; font-size:12px;")
    return lab


def section(text):
    lab = QLabel(text.upper())
    lab.setStyleSheet("color:#9F8BB5; font-size:11px; font-weight:700; margin-top:6px;")
    return lab


# ------------------------------------------------------------------------------------------------ editor --
class NoteEdit(QTextEdit):
    """Markdown editor: checklists you can tick, pictures you can paste or drop"""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setAcceptRichText(True)
        self.setTabChangesFocus(False)
        f = self.font()
        f.setPointSizeF(max(11.0, f.pointSizeF() + 1))
        self.setFont(f)
        self.document().setDocumentMargin(18)

    def mousePressEvent(self, e):
        c = self.cursorForPosition(e.position().toPoint())
        b = c.block()
        fmt = b.blockFormat()
        if fmt.marker() in (QTextBlockFormat.MarkerType.Checked, QTextBlockFormat.MarkerType.Unchecked):
            start = QTextCursor(b)
            if e.position().x() < self.cursorRect(start).left() + 2:     # the tick box left of the text
                fmt.setMarker(QTextBlockFormat.MarkerType.Unchecked
                              if fmt.marker() == QTextBlockFormat.MarkerType.Checked
                              else QTextBlockFormat.MarkerType.Checked)
                start.setBlockFormat(fmt)
                return
        super().mousePressEvent(e)

    def canInsertFromMimeData(self, src):
        return src.hasImage() or src.hasUrls() or super().canInsertFromMimeData(src)

    def insertFromMimeData(self, src):
        if src.hasImage():
            img = QImage(src.imageData())
            if not img.isNull():
                self.win.insert_picture(img)
                return
        if src.hasUrls():
            done = False
            for u in src.urls():
                p = u.toLocalFile()
                if p and p.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")):
                    img = QImage(p)
                    if not img.isNull():
                        self.win.insert_picture(img)
                        done = True
            if done:
                return
        if src.hasText() and not src.hasHtml():
            self.insertPlainText(src.text())
            return
        super().insertFromMimeData(src)


# ------------------------------------------------------------------------------------------------- vault --
class VaultPage(QWidget):
    """the password vault: locked / create / unlocked list + details"""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.vault = None
        self.cur = None
        self.loading = False
        self.last_use = time.monotonic()
        self.stack = QStackedWidget()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.stack)
        self.stack.addWidget(self._lock_page())
        self.stack.addWidget(self._open_page())
        self.save_timer = QTimer(self, singleShot=True, interval=600, timeout=self._save)
        self.idle = QTimer(self, interval=5000, timeout=self._idle_check)
        self.idle.start()
        self.code_timer = QTimer(self, interval=1000, timeout=self._show_code)
        self.clip_timer = QTimer(self, singleShot=True, timeout=self._clear_clip)
        self.clip_value = None

    # ---- pages
    def _lock_page(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.addStretch(1)
        box = QWidget()
        box.setMaximumWidth(420)
        b = QVBoxLayout(box)
        self.lock_title = QLabel()
        self.lock_title.setStyleSheet("font-size:20px; font-weight:700;")
        self.lock_title.setAlignment(Qt.AlignCenter)
        b.addWidget(self.lock_title)
        self.lock_text = dim("")
        self.lock_text.setAlignment(Qt.AlignCenter)
        b.addWidget(self.lock_text)
        self.pw1 = QLineEdit()
        self.pw1.setEchoMode(QLineEdit.Password)
        self.pw1.setPlaceholderText(_t("Master password"))
        self.pw1.returnPressed.connect(self._unlock)
        self.pw1.textChanged.connect(self._create_hint)
        b.addWidget(self.pw1)
        self.pw2 = QLineEdit()
        self.pw2.setEchoMode(QLineEdit.Password)
        self.pw2.setPlaceholderText(_t("The same again"))
        self.pw2.returnPressed.connect(self._unlock)
        b.addWidget(self.pw2)
        self.pw_hint = dim("")
        b.addWidget(self.pw_hint)
        self.unlock_btn = QPushButton()
        ui.primary(self.unlock_btn)
        self.unlock_btn.clicked.connect(self._unlock)
        b.addWidget(self.unlock_btn)
        self.lock_msg = QLabel("")
        self.lock_msg.setStyleSheet("color:#FF8FA3;")
        self.lock_msg.setWordWrap(True)
        b.addWidget(self.lock_msg)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(box)
        row.addStretch(1)
        v.addLayout(row)
        v.addStretch(2)
        return w

    def _open_page(self):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(8, 8, 8, 8)
        left = QVBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(_t("Search passwords …"))
        self.search.textChanged.connect(self._fill)
        left.addWidget(self.search)
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._pick)
        left.addWidget(self.list, 1)
        row = QHBoxLayout()
        add = QPushButton(_t("+ New"))
        ui.primary(add)
        add.clicked.connect(self.add)
        row.addWidget(add)
        more = QPushButton(_t("More …"))
        m = QMenu(more)
        m.addAction(_t("Import passwords (CSV from Chrome, Firefox, Bitwarden …) …"), self.import_csv)
        m.addAction(_t("Export passwords (CSV, not encrypted) …"), self.export_csv)
        m.addSeparator()
        m.addAction(_t("Passwords used more than once …"), self.show_reused)
        m.addAction(_t("Change master password …"), self.change_master)
        more.setMenu(m)
        row.addWidget(more)
        lock = QPushButton(_t("Lock"))
        lock.setToolTip(_t("Lock the vault now (Ctrl+L)"))
        lock.clicked.connect(self.lock)
        row.addWidget(lock)
        left.addLayout(row)
        lw = QWidget()
        lw.setLayout(left)
        lw.setMaximumWidth(330)
        h.addWidget(lw)
        self.detail = QWidget()
        f = QFormLayout(self.detail)
        f.setLabelAlignment(Qt.AlignRight)
        self.e_title = QLineEdit()
        f.addRow("Name", self.e_title)
        self.e_user = QLineEdit()
        f.addRow("Username", self._with(self.e_user, [("Copy", lambda: self.copy(self.e_user.text(), False))]))
        self.e_pw = QLineEdit()
        self.e_pw.setEchoMode(QLineEdit.Password)
        self.eye = QToolButton()
        self.eye.setText("👁")
        self.eye.setCheckable(True)
        self.eye.toggled.connect(lambda s: self.e_pw.setEchoMode(QLineEdit.Normal if s else QLineEdit.Password))
        pw_row = self._with(self.e_pw, [("Copy", lambda: self.copy(self.e_pw.text(), True)),
                                        ("New …", self.generate)])
        pw_row.layout().insertWidget(1, self.eye)
        f.addRow("Password", pw_row)
        self.e_strength = dim("")
        f.addRow("", self.e_strength)
        self.e_url = QLineEdit()
        self.e_url.setPlaceholderText("https://")
        f.addRow("Website", self._with(self.e_url, [("Open", self.open_url)]))
        self.e_totp = QLineEdit()
        self.e_totp.setPlaceholderText(_t("2FA secret or otpauth:// link (optional)"))
        f.addRow("2FA secret", self.e_totp)
        self.code = QPushButton("")
        self.code.setToolTip(_t("Click to copy the 2FA code"))
        self.code.setStyleSheet("font-size:22px; font-weight:700; letter-spacing:4px; text-align:left;")
        self.code.clicked.connect(lambda: self.copy(self.code.property("code") or "", False))
        f.addRow("2FA code", self.code)
        self.e_folder = QLineEdit()
        self.e_folder.setPlaceholderText(_t("e.g. Work, Bank, Shops"))
        f.addRow("Folder", self.e_folder)
        self.e_notes = QPlainTextEdit()
        self.e_notes.setPlaceholderText(_t("Notes (also encrypted)"))
        f.addRow("Notes", self.e_notes)
        self.e_changed = dim("")
        f.addRow("", self.e_changed)
        rm = QPushButton(_t("Delete this entry"))
        rm.clicked.connect(self.remove)
        f.addRow("", rm)
        for e in (self.e_title, self.e_user, self.e_pw, self.e_url, self.e_totp, self.e_folder):
            e.textChanged.connect(self._edited)
        self.e_notes.textChanged.connect(self._edited)
        self.e_pw.textChanged.connect(self._show_strength)
        self.empty = dim("Choose an entry on the left, or make a new one.")
        self.empty.setAlignment(Qt.AlignCenter)
        self.right = QStackedWidget()
        self.right.addWidget(self.empty)
        self.right.addWidget(self.detail)
        h.addWidget(self.right, 1)
        return w

    @staticmethod
    def _with(edit, buttons):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(edit, 1)
        for text, fn in buttons:
            b = QPushButton(text)
            b.clicked.connect(fn)
            h.addWidget(b)
        return w

    # ---- open / lock
    def set_folder(self, folder):
        if self.vault and self.vault.unlocked:
            self.lock()
        self.vault = vt.Vault(os.path.join(folder, vt.FILE))
        self.show_lock()

    def show_lock(self, msg=""):
        new = not self.vault.exists
        self.lock_title.setText(_t("Make your password vault") if new else "🔒 Passwords are locked")
        self.lock_text.setText(
            "Choose one strong master password. It opens all your passwords - write it down and keep it safe: "
            "nobody (not even Digonto) can open the vault without it." if new else
            "Type your master password to open them.")
        self.pw2.setVisible(new)
        self.pw_hint.setVisible(new)
        self.unlock_btn.setText(_t("Make the vault") if new else "Unlock")
        self.pw1.clear()
        self.pw2.clear()
        self.lock_msg.setText(msg)
        self.stack.setCurrentIndex(0)
        QTimer.singleShot(0, self.pw1.setFocus)

    def _create_hint(self, t):
        if self.pw2.isVisible():
            s, word = vt.strength(t)
            self.pw_hint.setText(f"Strength: {word}" + ("  -  at least 8 characters" if len(t) < 8 else ""))

    def _unlock(self):
        pw = self.pw1.text()
        if not pw:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            if not self.vault.exists:
                if pw != self.pw2.text():
                    self.lock_msg.setText(_t("The two passwords are not the same."))
                    return
                self.vault.create(pw)
            else:
                self.vault.unlock(pw)
        except vt.WrongPassword:
            self.lock_msg.setText(_t("Wrong master password."))
            self.pw1.selectAll()
            return
        except Exception as e:  # noqa: BLE001
            self.lock_msg.setText(str(e))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.pw1.clear()
        self.pw2.clear()
        self.lock_msg.setText("")
        self.last_use = time.monotonic()
        self.stack.setCurrentIndex(1)
        self._fill()
        self.code_timer.start()

    def lock(self):
        if self.vault and self.vault.unlocked:
            if self.save_timer.isActive():
                self.save_timer.stop()
                self._save()
            self.vault.lock()
        self.cur = None
        self.list.clear()
        self.code_timer.stop()
        self._clear_clip()
        if self.vault:
            self.show_lock()

    def touch(self):
        self.last_use = time.monotonic()

    def _idle_check(self):
        if self.vault and self.vault.unlocked and time.monotonic() - self.last_use > LOCK_AFTER:
            self.lock()
            self.lock_msg.setText(_t("Locked after 5 minutes without use."))

    # ---- list and details
    def _fill(self, *_):
        if not (self.vault and self.vault.unlocked):
            return
        keep = self.cur
        self.list.blockSignals(True)
        self.list.clear()
        sel = None
        for e in self.vault.find(self.search.text()):
            sub = e.get("username") or st_host(e.get("url"))
            it = QListWidgetItem(e.get("title") or "(no name)" + "")
            it.setText((e.get("title") or "(no name)") + (f"\n{sub}" if sub else ""))
            it.setData(Qt.UserRole, e["id"])
            self.list.addItem(it)
            if e["id"] == keep:
                sel = it
        self.list.blockSignals(False)
        if sel is not None:
            self.list.setCurrentItem(sel)
        elif self.list.count():
            self.list.setCurrentRow(0)
        else:
            self.cur = None
            self.right.setCurrentIndex(0)

    def _entry(self):
        return next((e for e in self.vault.entries if e["id"] == self.cur), None) if self.cur else None

    def _pick(self, it, _prev=None):
        if it is None:
            return
        if self.save_timer.isActive():
            self.save_timer.stop()
            self._save()
        self.cur = it.data(Qt.UserRole)
        e = self._entry()
        if e is None:
            return
        self.loading = True
        self.e_title.setText(e.get("title", ""))
        self.e_user.setText(e.get("username", ""))
        self.e_pw.setText(e.get("password", ""))
        self.eye.setChecked(False)
        self.e_url.setText(e.get("url", ""))
        self.e_totp.setText(e.get("totp", ""))
        self.e_folder.setText(e.get("folder", ""))
        self.e_notes.setPlainText(e.get("notes", ""))
        ch = e.get("changed")
        self.e_changed.setText(time.strftime("Changed %d.%m.%Y %H:%M", time.localtime(ch)) if ch else "")
        self.loading = False
        self._show_strength()
        self._show_code()
        self.right.setCurrentIndex(1)
        self.touch()

    def _edited(self, *_):
        if self.loading or not self.cur:
            return
        self.touch()
        self.save_timer.start()

    def _save(self):
        if not (self.vault and self.vault.unlocked and self.cur):
            return
        self.vault.update(self.cur, title=self.e_title.text().strip(), username=self.e_user.text().strip(),
                          password=self.e_pw.text(), url=self.e_url.text().strip(), totp=self.e_totp.text().strip(),
                          folder=self.e_folder.text().strip(), notes=self.e_notes.toPlainText())
        try:
            self.vault.save()
        except OSError as e:
            QMessageBox.warning(self, _t("Passwords"), f"Could not save the vault: {e}")
            return
        it = self.list.currentItem()
        if it is not None and it.data(Qt.UserRole) == self.cur:
            sub = self.e_user.text().strip() or st_host(self.e_url.text())
            it.setText((self.e_title.text().strip() or "(no name)") + (f"\n{sub}" if sub else ""))

    def _show_strength(self, *_):
        s, word = vt.strength(self.e_pw.text())
        colour = ["#FF6B6B", "#FF9F6B", "#F0C95A", "#7FD18B", "#4FD1A5"][s] if word else "#B9A9CC"
        self.e_strength.setText(f"<span style='color:{colour}'>●</span> {word}" if word else "")

    def _show_code(self):
        t = self.e_totp.text().strip() if self.cur else ""
        if not t:
            self.code.setText("-")
            self.code.setProperty("code", "")
            return
        try:
            c, left = vt.totp(t)
        except Exception:  # noqa: BLE001
            self.code.setText(_t("(not a valid 2FA secret)"))
            self.code.setProperty("code", "")
            return
        self.code.setText(f"{c[:len(c) // 2]} {c[len(c) // 2:]}   ({left} s)")
        self.code.setProperty("code", c)

    # ---- actions
    def add(self):
        if not (self.vault and self.vault.unlocked):
            return
        e = self.vault.add(title="New entry", password=vt.generate(20))
        self.vault.save()
        self.cur = e["id"]
        self.search.clear()
        self._fill()
        self.e_title.setFocus()
        self.e_title.selectAll()

    def remove(self):
        e = self._entry()
        if e is None:
            return
        if QMessageBox.question(self, _t("Passwords"), f"Delete “{e.get('title') or 'this entry'}”? This cannot be "
                                "undone.") != QMessageBox.Yes:
            return
        self.vault.remove(e["id"])
        self.vault.save()
        self.cur = None
        self._fill()

    def copy(self, text, secret):
        if not text:
            return
        QGuiApplication.clipboard().setText(text)
        self.touch()
        if secret:
            self.clip_value = text
            self.clip_timer.start(CLIP_CLEAR * 1000)
            self.win.toast(f"Copied - it leaves the clipboard in {CLIP_CLEAR} seconds")
        else:
            self.win.toast("Copied")

    def _clear_clip(self):
        if self.clip_value and QGuiApplication.clipboard().text() == self.clip_value:
            QGuiApplication.clipboard().clear()
        self.clip_value = None

    def open_url(self):
        u = self.e_url.text().strip()
        if u:
            QDesktopServices.openUrl(QUrl(u if "://" in u else "https://" + u))

    def generate(self):
        d = GenDialog(self)
        if d.exec() == QDialog.Accepted and d.value:
            if self.e_pw.text() and QMessageBox.question(
                    self, _t("Passwords"), "Replace the password of this entry? (The old one is kept in its history.)") \
                    != QMessageBox.Yes:
                return
            self.e_pw.setText(d.value)
            self.eye.setChecked(True)

    def import_csv(self):
        f, _ = QFileDialog.getOpenFileName(self, _t("Import passwords"), os.path.expanduser("~"), "CSV (*.csv)")
        if not f:
            return
        try:
            with open(f, encoding="utf-8-sig", errors="replace") as fh:
                n = self.vault.import_csv(fh.read())
            self.vault.save()
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, _t("Import"), f"Could not import: {e}")
            return
        self._fill()
        QMessageBox.information(self, _t("Import"), f"{n} password(s) imported.\n\nNow delete the CSV file: it is not "
                                "encrypted.")

    def export_csv(self):
        if QMessageBox.warning(self, _t("Export"), "The exported file is NOT encrypted: anyone who gets it can read all "
                               "your passwords. Export anyway?", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        f, _ = QFileDialog.getSaveFileName(self, _t("Export passwords"), os.path.expanduser("~/passwords.csv"),
                                           "CSV (*.csv)")
        if f:
            with open(f, "w", encoding="utf-8", newline="") as fh:
                fh.write(self.vault.export_csv())

    def show_reused(self):
        r = self.vault.reused()
        if not r:
            QMessageBox.information(self, _t("Passwords"), "Every password is used only once. 👍")
            return
        lines = [", ".join(t) for t in r.values()]
        QMessageBox.information(self, _t("Passwords"), "The same password is used for:\n\n• " + "\n• ".join(lines) +
                                "\n\nBetter: a different password for each (use “New …”).")

    def change_master(self):
        old, ok = QInputDialog.getText(self, _t("Change master password"), "Current master password:", QLineEdit.Password)
        if not ok:
            return
        new, ok = QInputDialog.getText(self, _t("Change master password"), "New master password (8+ characters):",
                                       QLineEdit.Password)
        if not ok:
            return
        again, ok = QInputDialog.getText(self, _t("Change master password"), "New master password again:",
                                         QLineEdit.Password)
        if not ok:
            return
        if new != again:
            QMessageBox.warning(self, _t("Passwords"), "The two new passwords are not the same.")
            return
        try:
            self.vault.change_password(old, new)
        except vt.WrongPassword:
            QMessageBox.warning(self, _t("Passwords"), "The current master password is wrong.")
            return
        except ValueError as e:
            QMessageBox.warning(self, _t("Passwords"), str(e))
            return
        QMessageBox.information(self, _t("Passwords"), "Done. Use the new master password from now on.")


def st_host(url):
    return vt.host(url) if url else ""


class GenDialog(QDialog):
    """make a strong password"""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(_t("New password"))
        self.value = ""
        v = QVBoxLayout(self)
        self.out = QLineEdit()
        self.out.setReadOnly(True)
        self.out.setStyleSheet("font-family: monospace; font-size: 16px;")
        v.addWidget(self.out)
        self.info = dim("")
        v.addWidget(self.info)
        f = QFormLayout()
        self.len = QSlider(Qt.Horizontal)
        self.len.setRange(8, 64)
        self.len.setValue(20)
        self.len_lab = QLabel()
        row = QHBoxLayout()
        row.addWidget(self.len, 1)
        row.addWidget(self.len_lab)
        f.addRow("Length", row)
        self.digits = QCheckBox(_t("Numbers"))
        self.digits.setChecked(True)
        self.symbols = QCheckBox(_t("Symbols (!#$ …)"))
        self.symbols.setChecked(True)
        self.words = QCheckBox(_t("Easy to type (syllables)"))
        f.addRow("", self.digits)
        f.addRow("", self.symbols)
        f.addRow("", self.words)
        v.addLayout(f)
        row = QHBoxLayout()
        again = QPushButton(_t("Another one"))
        again.clicked.connect(self.make)
        row.addWidget(again)
        row.addStretch(1)
        cancel = QPushButton(_t("Cancel"))
        cancel.clicked.connect(self.reject)
        use = QPushButton(_t("Use it"))
        ui.primary(use)
        use.clicked.connect(self._use)
        row.addWidget(cancel)
        row.addWidget(use)
        v.addLayout(row)
        for w in (self.digits, self.symbols, self.words):
            w.toggled.connect(self.make)
        self.len.valueChanged.connect(self.make)
        self.resize(460, 280)
        self.make()

    def make(self, *_):
        self.len_lab.setText(str(self.len.value()))
        self.out.setText(vt.generate(self.len.value(), self.digits.isChecked(), self.symbols.isChecked(),
                                     self.words.isChecked()))
        self.info.setText(_t("Strength: ") + vt.strength(self.out.text())[1])

    def _use(self):
        self.value = self.out.text()
        self.accept()


# -------------------------------------------------------------------------------------------------- main --
class Activity(QObject):
    """any key or click in the vault keeps it open"""

    def __init__(self, page):
        super().__init__(page)
        self.page = page

    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.KeyPress, QEvent.MouseButtonPress):
            self.page.touch()
        return False


class Main(QMainWindow):
    def __init__(self, folder=None):
        super().__init__()
        self.icon = ui.app_icon(HERE, SLUG)
        self.setWindowIcon(self.icon)
        self.setWindowTitle(APP_NAME)
        self.store = None
        self.note = None
        self.view = ("all", None)          # ("all"|"pinned"|"book"|"trash"|"vault", notebook)
        self.loading = False
        self.saving = QTimer(self, singleShot=True, interval=700, timeout=self.save_note)
        self._toast_lab = None
        # ---- sidebar
        self.side = QListWidget()
        self.side.setMaximumWidth(230)
        self.side.currentItemChanged.connect(self._side_pick)
        self.side.setContextMenuPolicy(Qt.CustomContextMenu)
        self.side.customContextMenuRequested.connect(self._side_menu)
        sb = QPushButton(_t("+ Notebook"))
        sb.clicked.connect(self.new_notebook)
        sv = QVBoxLayout()
        sv.setContentsMargins(8, 8, 0, 8)
        sv.addWidget(self.side, 1)
        sv.addWidget(sb)
        sw = QWidget()
        sw.setLayout(sv)
        sw.setMaximumWidth(240)
        # ---- note list
        self.search = QLineEdit()
        self.search.setPlaceholderText(_t("Search notes … (Ctrl+F)"))
        self.search.textChanged.connect(self.fill_list)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setSpacing(2)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.currentItemChanged.connect(self._list_pick)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._list_menu)
        self.new_btn = QPushButton(_t("+ New note"))
        ui.primary(self.new_btn)
        self.new_btn.clicked.connect(self.new_note)
        lv = QVBoxLayout()
        lv.setContentsMargins(0, 8, 0, 8)
        lv.addWidget(self.search)
        lv.addWidget(self.list, 1)
        lv.addWidget(self.new_btn)
        self.list_w = QWidget()
        self.list_w.setLayout(lv)
        self.list_w.setMinimumWidth(230)
        # ---- editor
        self.title = QLineEdit()
        self.title.setPlaceholderText(_t("Title"))
        self.title.setStyleSheet("font-size:20px; font-weight:700; border:none; background:transparent;")
        self.title.textEdited.connect(lambda _t: self.saving.start())
        self.edit = NoteEdit(self)
        self.edit.textChanged.connect(self._edited)
        tools = QHBoxLayout()
        for label, tip, fn in (("B", "Bold (Ctrl+B)", self.bold), ("I", "Italic (Ctrl+I)", self.italic),
                               ("H", "Heading", self.heading), ("•", "List", self.bullets),
                               ("☑", "Checklist (Ctrl+Shift+C)", self.checklist), ("🔗", "Link", self.link),
                               ("🖼", "Picture", self.picture)):
            b = QToolButton()
            b.setText(label)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            tools.addWidget(b)
        tools.addStretch(1)
        self.pin_btn = QToolButton()
        self.pin_btn.setText("📌")
        self.pin_btn.setCheckable(True)
        self.pin_btn.setToolTip(_t("Pin to the top"))
        self.pin_btn.clicked.connect(self.toggle_pin)
        tools.addWidget(self.pin_btn)
        self.colour_btn = QToolButton()
        self.colour_btn.setText("●")
        self.colour_btn.setToolTip(_t("Colour"))
        cm = QMenu(self.colour_btn)
        for c in st.COLOURS:
            pm = QPixmap(14, 14)
            pm.fill(QColor(c) if c else Qt.transparent)
            cm.addAction(QIcon(pm), c or "No colour", lambda c=c: self.set_colour(c))
        self.colour_btn.setMenu(cm)
        self.colour_btn.setPopupMode(QToolButton.InstantPopup)
        tools.addWidget(self.colour_btn)
        self.move_btn = QToolButton()
        self.move_btn.setText("📁")
        self.move_btn.setToolTip(_t("Move to a notebook"))
        self.move_btn.clicked.connect(self.move_note)
        tools.addWidget(self.move_btn)
        self.del_btn = QToolButton()
        self.del_btn.setText("🗑")
        self.del_btn.setToolTip(_t("Delete (to the trash)"))
        self.del_btn.clicked.connect(self.delete_note)
        tools.addWidget(self.del_btn)
        self.when = dim("")
        ev = QVBoxLayout()
        ev.setContentsMargins(6, 8, 8, 8)
        ev.addWidget(self.title)
        ev.addWidget(self.when)
        ev.addLayout(tools)
        ev.addWidget(self.edit, 1)
        self.editor = QWidget()
        self.editor.setLayout(ev)
        self.empty = dim("No note open. Make a new one with “+ New note” (Ctrl+N).")
        self.empty.setAlignment(Qt.AlignCenter)
        self.trash_bar = QWidget()
        tb = QHBoxLayout(self.trash_bar)
        tb.setContentsMargins(6, 0, 6, 0)
        tb.addWidget(dim("This note is in the trash."))
        rb = QPushButton(_t("Put it back"))
        rb.clicked.connect(self.restore_note)
        tb.addWidget(rb)
        tb.addStretch(1)
        ev.insertWidget(0, self.trash_bar)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.empty)
        self.pages.addWidget(self.editor)
        self.vault = VaultPage(self)
        self.vault.installEventFilter(Activity(self.vault))
        for c in self.vault.findChildren(QWidget):
            c.installEventFilter(Activity(self.vault))
        self.main_stack = QStackedWidget()
        notes = QSplitter(Qt.Horizontal)
        notes.addWidget(self.list_w)
        notes.addWidget(self.pages)
        notes.setStretchFactor(1, 1)
        notes.setSizes([300, 700])
        self.main_stack.addWidget(notes)
        self.main_stack.addWidget(self.vault)
        body = QSplitter(Qt.Horizontal)
        body.addWidget(sw)
        body.addWidget(self.main_stack)
        body.setStretchFactor(1, 1)
        body.setSizes([210, 1000])
        central = QWidget()
        cl = QVBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        self.header = ui.make_header(APP_NAME, "Notes, checklists and passwords", self.icon, self.about)
        cl.addWidget(self.header)
        cl.addWidget(body, 1)
        self.setCentralWidget(central)
        self.build_menu()
        self.resize(1180, 760)
        geo = settings().value("geometry")
        if geo:
            try:
                self.restoreGeometry(geo)
            except Exception:  # noqa: BLE001
                pass
        self.open_folder(folder or settings().value("folder") or st.default_folder())

    # ---- menus
    def build_menu(self):
        mb = self.menuBar()

        def act(menu, text, fn, sc=None):
            a = QAction(text, self)
            if sc:
                a.setShortcut(QKeySequence(sc))
            a.triggered.connect(fn)
            menu.addAction(a)
            return a
        fm = mb.addMenu(_t("File"))
        act(fm, "New note", self.new_note, "Ctrl+N")
        act(fm, "New notebook …", self.new_notebook, "Ctrl+Shift+N")
        act(fm, "Import notes (Markdown / text files) …", self.import_files)
        act(fm, "Export this note as PDF …", self.export_pdf)
        fm.addSeparator()
        act(fm, "Notes folder …", self.choose_folder)
        act(fm, "Show the notes folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.store.root)))
        fm.addSeparator()
        act(fm, "Exit", self.close, "Ctrl+Q")
        em = mb.addMenu(_t("Edit"))
        act(em, "Find", lambda: (self.search.setFocus(), self.search.selectAll()), "Ctrl+F")
        act(em, "Bold", self.bold, "Ctrl+B")
        act(em, "Italic", self.italic, "Ctrl+I")
        act(em, "Checklist", self.checklist, "Ctrl+Shift+C")
        act(em, "Insert picture …", self.picture)
        pm = mb.addMenu(_t("Passwords"))
        act(pm, "Open passwords", lambda: self.goto_vault(), "Ctrl+P")
        act(pm, "Lock now", lambda: self.vault.lock(), "Ctrl+L")
        act(pm, "Make a strong password …", lambda: GenDialog(self).exec())
        ui.install_help_menu(self, APP_NAME, self.about)

    def about(self):
        html = ("<p>Notes with checklists and pictures, in notebooks - saved as plain Markdown files in a folder you "
                "choose. Put the folder in Digonto Sync and every computer has the same notes.</p>"
                "<p>Passwords: an encrypted vault (scrypt + AES-256-GCM) with 2FA codes, a password generator and "
                "import from your browser or Bitwarden. Only your master password opens it.</p>")
        fr = getattr(ui, "_dg_frame", None)
        if fr is not None and hasattr(fr, "about_window"):
            fr.about_window(self, APP_NAME, VERSION, html, self.icon)
        else:
            QMessageBox.about(self, f"About {APP_NAME}", f"<h3>{APP_NAME} {VERSION}</h3>" + html)

    def toast(self, text):
        if self._toast_lab is None:
            self._toast_lab = QLabel(self)
            self._toast_lab.setStyleSheet("background: rgba(30,20,50,230); color: white; border-radius: 10px; "
                                          "padding: 8px 14px;")
        t = self._toast_lab
        t.setText(text)
        t.adjustSize()
        t.move((self.width() - t.width()) // 2, self.height() - t.height() - 30)
        t.show()
        t.raise_()
        QTimer.singleShot(2200, t.hide)

    # ---- folder
    def open_folder(self, folder):
        self.save_note()
        try:
            self.store = st.Store(folder)
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"Cannot use this folder:\n{folder}\n\n{e}")
            self.store = st.Store(st.default_folder())
        settings().setValue("folder", self.store.root)
        self.vault.set_folder(self.store.root)
        self.note = None
        self.fill_side()
        first = not self.store.notes()
        if first and not os.listdir(self.store.root):
            n = self.store.new_note("Welcome", text=WELCOME)
            self.fill_list()
            self.open_note(n)

    def choose_folder(self):
        d = QFileDialog.getExistingDirectory(self, _t("Notes folder"), self.store.root)
        if d:
            self.open_folder(d)

    # ---- sidebar
    def fill_side(self):
        keep = self.view
        self.side.blockSignals(True)
        self.side.clear()

        def add(text, key):
            it = QListWidgetItem(text)
            it.setData(Qt.UserRole, key)
            self.side.addItem(it)
            return it
        items = [add("📝  All notes", ("all", None)), add("📌  Pinned", ("pinned", None))]
        for b in self.store.notebooks():
            depth = b.count("/")
            items.append(add("   " * depth + "📁  " + b.split("/")[-1], ("book", b)))
        items.append(add("🗑  Trash", ("trash", None)))
        sep = QListWidgetItem("")
        sep.setFlags(Qt.NoItemFlags)
        sep.setSizeHint(QSize(10, 10))
        self.side.addItem(sep)
        items.append(add("🔒  Passwords", ("vault", None)))
        self.side.blockSignals(False)
        cur = next((i for i in items if i.data(Qt.UserRole) == keep), items[0])
        self.side.setCurrentItem(cur)
        self._side_pick(cur)

    def _side_pick(self, it, _prev=None):
        if it is None or it.data(Qt.UserRole) is None:
            return
        self.save_note()
        self.view = tuple(it.data(Qt.UserRole))
        if self.view[0] == "vault":
            self.main_stack.setCurrentIndex(1)
            return
        self.main_stack.setCurrentIndex(0)
        self.new_btn.setEnabled(self.view[0] != "trash")
        self.fill_list()

    def goto_vault(self):
        for i in range(self.side.count()):
            d = self.side.item(i).data(Qt.UserRole)
            if d and d[0] == "vault":
                self.side.setCurrentRow(i)

    def _side_menu(self, pos):
        it = self.side.itemAt(pos)
        d = it.data(Qt.UserRole) if it else None
        m = QMenu(self)
        m.addAction(_t("New notebook …"), self.new_notebook)
        if d and d[0] == "book":
            m.addAction(_t("Rename notebook …"), lambda: self.rename_notebook(d[1]))
        if d and d[0] == "trash":
            m.addAction(_t("Empty the trash …"), self.empty_trash)
        m.exec(self.side.mapToGlobal(pos))

    def new_notebook(self):
        name, ok = QInputDialog.getText(self, _t("New notebook"), "Name (use / for a notebook inside another):")
        if ok and name.strip():
            b = self.store.add_notebook(name.strip())
            self.view = ("book", b)
            self.fill_side()

    def rename_notebook(self, book):
        name, ok = QInputDialog.getText(self, _t("Rename notebook"), "New name:", text=book.split("/")[-1])
        if not ok or not name.strip():
            return
        src = os.path.join(self.store.root, *book.split("/"))
        dst = os.path.join(os.path.dirname(src), st.safe_name(name))
        if os.path.exists(dst):
            QMessageBox.warning(self, APP_NAME, "A notebook with this name exists already.")
            return
        self.save_note()
        os.replace(src, dst)
        new = os.path.relpath(dst, self.store.root).replace(os.sep, "/")
        old_keys = [k for k in self.store.meta if k.startswith(book + "/")]
        for k in old_keys:
            self.store.meta[new + k[len(book):]] = self.store.meta.pop(k)
        self.store._save_meta()
        self.note = None
        self.view = ("book", new)
        self.fill_side()

    def empty_trash(self):
        if QMessageBox.question(self, APP_NAME, "Delete every note in the trash for good?") == QMessageBox.Yes:
            self.store.empty_trash()
            self.fill_list()

    # ---- list
    def _notes_for_view(self):
        kind, book = self.view
        if kind == "trash":
            return self.store.notes(trash=True)
        notes = self.store.notes(book if kind == "book" else None)
        if kind == "pinned":
            notes = [n for n in notes if n.meta().get("pinned")]
        return notes

    def fill_list(self, *_):
        if self.store is None:
            return
        keep = self.note.path if self.note else None
        notes = self.store.search(self.search.text(), self._notes_for_view())
        self.list.blockSignals(True)
        self.list.clear()
        sel = None
        for n in notes:
            m = n.meta()
            pin = "📌 " if m.get("pinned") else ""
            book = f"  ·  {n.notebook}" if n.notebook and self.view[0] != "book" else ""
            it = QListWidgetItem(f"{pin}{n.title}\n{st.stamp(n.mtime)}{book}  {n.preview(70)}")
            it.setData(Qt.UserRole, n.path)
            it.setToolTip(n.preview(240))
            if m.get("colour"):
                pm = QPixmap(10, 34)
                pm.fill(QColor(m["colour"]))
                it.setIcon(QIcon(pm))
            self.list.addItem(it)
            if n.path == keep:
                sel = it
        self.list.blockSignals(False)
        if sel is not None:
            self.list.setCurrentItem(sel)
        elif self.list.count() and (self.note is None or keep is None):
            self.list.setCurrentRow(0)
        elif not self.list.count():
            self.note = None
            self.pages.setCurrentIndex(0)

    def _list_pick(self, it, _prev=None):
        if it is None:
            return
        path = it.data(Qt.UserRole)
        if self.note is not None and self.note.path == path:
            return
        self.save_note()
        if os.path.exists(path):
            self.open_note(st.Note(self.store, path))

    def _list_menu(self, pos):
        it = self.list.itemAt(pos)
        if it is None:
            return
        m = QMenu(self)
        if self.view[0] == "trash":
            m.addAction(_t("Put it back"), self.restore_note)
        else:
            m.addAction(_t("Pin / unpin"), self.toggle_pin)
            m.addAction(_t("Move to a notebook …"), self.move_note)
            m.addAction(_t("Delete"), self.delete_note)
        m.exec(self.list.mapToGlobal(pos))

    # ---- one note
    def open_note(self, n):
        self.note = n
        self.loading = True
        text = n.read()
        lines = text.splitlines()
        if lines and lines[0].startswith("# ") and lines[0][2:].strip() == n.title:      # the title line is shown above
            text = "\n".join(lines[1:]).lstrip("\n")
        doc = self.edit.document()
        doc.setBaseUrl(QUrl.fromLocalFile(os.path.dirname(n.path) + "/"))
        doc.setMarkdown(text, MD)
        self.title.setText(n.title)
        in_trash = st.TRASH in n.path.split(os.sep)
        self.trash_bar.setVisible(in_trash)
        for w in (self.title, self.edit):
            w.setReadOnly(in_trash)
        for b in (self.pin_btn, self.colour_btn, self.move_btn, self.del_btn):
            b.setEnabled(not in_trash)
        self.pin_btn.setChecked(bool(n.meta().get("pinned")))
        self.when.setText(_t("Changed ") + time.strftime("%d.%m.%Y %H:%M", time.localtime(n.mtime)) +
                          (f"   ·   📁 {n.notebook}" if n.notebook else ""))
        self.pages.setCurrentIndex(1)
        self.loading = False

    def _edited(self):
        if not self.loading and self.note is not None:
            self.saving.start()

    def save_note(self):
        if self.saving.isActive():
            self.saving.stop()
        n = self.note
        if n is None or self.store is None or self.edit.isReadOnly() or not os.path.exists(n.path):
            return
        body = self.edit.document().toMarkdown(MD).rstrip() + "\n"
        title = self.title.text().strip() or "Untitled"
        text = f"# {title}\n\n{body}" if body.strip() else f"# {title}\n"
        changed = text != n.read()
        if st.safe_name(title) != n.title:
            n = self.store.rename(n, title)
            self.note = n
            changed = True
        if changed:
            n.write(text)
            QTimer.singleShot(0, self.fill_list)        # not now: this may run inside a click on the list

    def new_note(self):
        if self.view[0] in ("trash", "vault"):
            self.view = ("all", None)
            self.fill_side()
        self.save_note()
        book = self.view[1] if self.view[0] == "book" else ""
        n = self.store.new_note("New note", notebook=book, text="")
        self.search.clear()
        self.note = n
        self.fill_list()
        self.open_note(n)
        self.title.setFocus()
        self.title.selectAll()

    def delete_note(self):
        if self.note is None:
            return
        self.save_note()
        self.store.trash(self.note)
        self.note = None
        self.fill_list()
        self.toast("Moved to the trash")

    def restore_note(self):
        if self.note is None:
            return
        n = self.store.restore(self.note)
        self.note = None
        self.fill_list()
        self.toast(f"“{n.title}” is back in All notes")

    def toggle_pin(self):
        if self.note is None:
            return
        on = not self.note.meta().get("pinned")
        self.store.set_meta(self.note, pinned=on)
        self.pin_btn.setChecked(on)
        self.fill_list()

    def set_colour(self, c):
        if self.note is not None:
            self.store.set_meta(self.note, colour=c)
            self.fill_list()

    def move_note(self):
        if self.note is None:
            return
        books = ["(no notebook)"] + self.store.notebooks()
        b, ok = QInputDialog.getItem(self, _t("Move note"), "Notebook:", books, 0, False)
        if not ok:
            return
        self.save_note()
        self.note = self.store.move(self.note, "" if b == books[0] else b)
        self.fill_list()
        self.open_note(self.note)

    def import_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, _t("Import notes"), os.path.expanduser("~"),
                                                "Notes (*.md *.txt *.markdown)")
        book = self.view[1] if self.view[0] == "book" else ""
        for f in files:
            try:
                with open(f, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError:
                continue
            self.store.new_note(os.path.splitext(os.path.basename(f))[0], notebook=book, text=text)
        if files:
            self.fill_list()

    def export_pdf(self):
        if self.note is None:
            return
        self.save_note()
        f, _ = QFileDialog.getSaveFileName(self, _t("Export as PDF"), os.path.expanduser(f"~/{self.note.title}.pdf"),
                                           "PDF (*.pdf)")
        if not f:
            return
        from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter
        w = QPdfWriter(f)
        w.setPageSize(QPageSize(QPageSize.A4))
        w.setPageMargins(__import__("PySide6.QtCore", fromlist=["QMarginsF"]).QMarginsF(18, 18, 18, 18),
                         QPageLayout.Millimeter)
        doc = QTextDocument()
        doc.setBaseUrl(QUrl.fromLocalFile(os.path.dirname(self.note.path) + "/"))
        doc.setMarkdown(self.note.read(), MD)
        doc.print_(w)
        self.toast("PDF saved")

    # ---- formatting
    def _merge(self, fmt):
        c = self.edit.textCursor()
        if not c.hasSelection():
            c.select(QTextCursor.WordUnderCursor)
        c.mergeCharFormat(fmt)
        self.edit.mergeCurrentCharFormat(fmt)

    def bold(self):
        f = QTextCharFormat()
        f.setFontWeight(QFont.Normal if self.edit.fontWeight() > QFont.Normal else QFont.Bold)
        self._merge(f)

    def italic(self):
        f = QTextCharFormat()
        f.setFontItalic(not self.edit.fontItalic())
        self._merge(f)

    def heading(self):
        c = self.edit.textCursor()
        bf = c.blockFormat()
        level = (bf.headingLevel() % 3) + 1 if bf.headingLevel() < 3 else 0
        bf.setHeadingLevel(level)
        c.setBlockFormat(bf)
        cf = QTextCharFormat()
        sizes = {0: self.edit.font().pointSizeF(), 1: self.edit.font().pointSizeF() * 1.6,
                 2: self.edit.font().pointSizeF() * 1.35, 3: self.edit.font().pointSizeF() * 1.15}
        cf.setFontPointSize(sizes[level])
        cf.setFontWeight(QFont.Bold if level else QFont.Normal)
        c.select(QTextCursor.BlockUnderCursor)
        c.mergeCharFormat(cf)

    def bullets(self):
        c = self.edit.textCursor()
        if c.currentList():
            bf = c.blockFormat()
            c.currentList().remove(c.block())
            bf.setIndent(0)
            c.setBlockFormat(bf)
        else:
            c.createList(QTextListFormat.ListDisc)

    def checklist(self):
        c = self.edit.textCursor()
        c.beginEditBlock()
        if not c.currentList():
            c.createList(QTextListFormat.ListDisc)
        start, end = c.selectionStart(), c.selectionEnd()
        b = self.edit.document().findBlock(start)
        while b.isValid() and b.position() <= end:
            bc = QTextCursor(b)
            bf = b.blockFormat()
            bf.setMarker(QTextBlockFormat.MarkerType.NoMarker if bf.marker() != QTextBlockFormat.MarkerType.NoMarker
                         else QTextBlockFormat.MarkerType.Unchecked)
            bc.setBlockFormat(bf)
            b = b.next()
        c.endEditBlock()

    def link(self):
        c = self.edit.textCursor()
        url, ok = QInputDialog.getText(self, _t("Link"), "Address (https://…):")
        if not ok or not url.strip():
            return
        f = QTextCharFormat()
        f.setAnchor(True)
        f.setAnchorHref(url.strip())
        f.setForeground(QColor("#8FB8FF"))
        f.setFontUnderline(True)
        if c.hasSelection():
            c.mergeCharFormat(f)
        else:
            c.insertText(url.strip(), f)

    def picture(self):
        f, _ = QFileDialog.getOpenFileName(self, _t("Picture"), os.path.expanduser("~"),
                                           "Pictures (*.png *.jpg *.jpeg *.gif *.webp *.bmp)")
        if f:
            img = QImage(f)
            if not img.isNull():
                self.insert_picture(img)

    def insert_picture(self, img):
        if self.note is None:
            return
        if img.width() > 1600:
            img = img.scaledToWidth(1600, Qt.SmoothTransformation)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        p = self.store.save_media(bytes(ba))
        rel = os.path.relpath(p, os.path.dirname(self.note.path)).replace(os.sep, "/")
        c = self.edit.textCursor()
        c.beginEditBlock()
        if c.block().text().strip() or c.currentList():      # a picture gets its own line, outside any list
            c.movePosition(QTextCursor.EndOfBlock)
            c.insertBlock(QTextBlockFormat(), QTextCharFormat())
            if c.currentList():
                c.currentList().remove(c.block())
        c.insertImage(rel)
        c.insertBlock(QTextBlockFormat(), QTextCharFormat())
        c.endEditBlock()
        self.edit.setTextCursor(c)

    def closeEvent(self, e):
        self.save_note()
        self.vault.lock()
        settings().setValue("geometry", self.saveGeometry())
        super().closeEvent(e)


WELCOME = """# Welcome

Your notes are plain **Markdown** files in your notes folder (File > Notes folder). Put that folder into your Digonto \
Sync folder and every computer has the same notes.

- [x] Make a note with **+ New note** (Ctrl+N)
- [ ] Tick a box like this one: click it
- [ ] Paste or drop a picture into a note
- [ ] Open **Passwords** on the left and make your password vault

Notebooks are folders: **+ Notebook**. Deleted notes go to the trash first.
"""


def main():
    if "--version" in sys.argv:
        print(VERSION)
        return
    ui.mac_app_name(APP_NAME)
    app = QApplication(sys.argv)
    if ui.forward_to_running(SLUG, sys.argv[1:]):
        os._exit(0)
    ui.setup_app(app, APP_NAME, SLUG, ui.app_icon(HERE, SLUG))
    w = Main()
    w.show()

    def _open(p):
        if p.lower().endswith((".md", ".txt", ".markdown")):
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    n = w.store.new_note(os.path.splitext(os.path.basename(p))[0], text=fh.read())
                w.fill_list()
                w.open_note(n)
            except OSError:
                pass
        return w
    for a in sys.argv[1:]:
        if os.path.isfile(a):
            _open(a)
    ui.serve_single(SLUG, w, _open)
    rc = app.exec()
    os._exit(rc)


if __name__ == "__main__":
    main()
