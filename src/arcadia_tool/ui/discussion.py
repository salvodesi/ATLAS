"""«Discussione» in the sheet of an ADR or of a CQ: the messages of the members of the teams, each in a box of its own
with the circle of its author (their initials), the answers under the message they answer (see
model.discussions.thread), and the box to write a new message at the bottom. «Rispondi» opens a box right under the
message, to answer it there. A message is saved at once, on its own (the sheet does not need to be in edit mode,
and its changes in progress are not saved with it): it reaches the others when the project is published and sent,
as any other change (see model.discussions)."""
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
                               QPlainTextEdit, QPushButton, QToolButton, QVBoxLayout, QWidget)

from arcadia_tool.documents.values import plain
from arcadia_tool.model import discussions as d
from arcadia_tool.model import reopening as ro
from arcadia_tool.model.feedback import STANCE_COLORS
from arcadia_tool.model.mentions import TAG, emphasized
from arcadia_tool.model.teams import memberships
from arcadia_tool.ui.avatar import NO_ONE, Avatar
from arcadia_tool.ui.busy import save_project
from arcadia_tool.ui.element_editor import card
from arcadia_tool.ui.theme import ACCENT, BORDER, MUTED, TEXT, icon

QUOTE_LENGTH = 140
INDENT = 44  # how much an answer is moved to the right of the message it answers
MAX_DEPTH = 4  # deeper answers are not moved further (they say whom they answer)
LINE = "#D5DCE5"  # the line joining the answers to their message
NEW_BORDER, NEW_BACKGROUND = "#A8C3EA", "#F5F9FF"  # a message not seen yet


def _short(text):
    """The start of a message quoted, as plain text (without the marks of Markdown)."""
    text = " ".join(plain(TAG.sub(lambda m: "@" + m.group(1).replace("\\", "").strip(), text or ""))
                    .replace("`", "").split())
    return text if len(text) <= QUOTE_LENGTH else text[:QUOTE_LENGTH].rstrip() + "…"


def _chip(text, fg, bg, tip=""):
    chip = QLabel(text)
    chip.setStyleSheet(f"color: {fg}; background: {bg}; font-weight: 600; padding: 1px 7px; border-radius: 4px;")
    chip.setToolTip(tip)
    return chip


def _team_key(team):
    return (team.get("id") or team.get("name") or "") if team is not None else ""


class Composer(QFrame):
    """The box to write a message: a new one (at the bottom of the discussion), or the answer to `reply_to` (right
    under it). The circle of the user, the text (with «@» to tag), the files attached, the team they write for."""

    def __init__(self, discussion, reply_to=None):
        super().__init__(objectName="composer")
        self.discussion, self.reply_to = discussion, reply_to
        self.files = []  # [(name, bytes)] attached to the message being written
        project, user = discussion.project, discussion.user
        model = project.model
        self.setStyleSheet(f"QFrame#composer {{ background: #F8FAFC; border: 1px solid {BORDER}; "
                           "border-radius: 8px; }")
        teams = [t for t, _row in memberships(model, user)]
        outer = QHBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(10)
        outer.addWidget(Avatar(getattr(user, "full_name", "") or "", _team_key(teams[0] if teams else None),
                               30 if reply_to is not None else 34), 0, Qt.AlignTop)
        layout = QVBoxLayout()
        layout.setSpacing(6)
        outer.addLayout(layout, 1)
        self.replying = QLabel(objectName="muted")
        self.replying.setWordWrap(True)
        if reply_to is not None:
            self.replying.setText(f"In risposta a {reply_to.get('author') or 'un messaggio'}: «"
                                  f"{_short(reply_to.get('text'))}»")
            layout.addWidget(self.replying)
        self.replying.setVisible(reply_to is not None)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText(
            f"Rispondi a {reply_to.get('author') or 'questo messaggio'}… (con «@» menzioni la DA, un team o un suo "
            "membro)" if reply_to is not None else
            "Scrivi un nuovo messaggio… (si può usare la formattazione Markdown: **grassetto**, elenchi con «-»; con "
            "«@» menzioni la DA, un team o un suo membro)")
        self.text.setFixedHeight(70 if reply_to is not None else 90)
        self.text.setStyleSheet(f"QPlainTextEdit {{ background: white; border: 1px solid {BORDER}; "
                                "border-radius: 6px; padding: 4px; }")
        self.text.textChanged.connect(self._update)
        layout.addWidget(self.text)
        self.team = QComboBox()
        for t in teams:
            self.team.addItem(model.label(t), t.uuid)
        self.team.setToolTip("Il team per cui scrivi")
        self.team.setVisible(self.team.count() > 1)
        from arcadia_tool.ui.mentions import attach as attach_mentions, mention_button
        self.mentions = attach_mentions(self.text, model)
        attach = QToolButton()
        attach.setIcon(icon("mdi6.paperclip"))
        attach.setText("Allega file…")
        attach.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        attach.clicked.connect(lambda _c=False: self.attach())
        self.attached = QLabel(objectName="muted")
        self.attached.setWordWrap(True)
        self.clear_files = QToolButton(autoRaise=True)
        self.clear_files.setIcon(icon("mdi6.close"))
        self.clear_files.setToolTip("Togli gli allegati")
        self.clear_files.clicked.connect(lambda _c=False: self._set_files([]))
        self.send_button = QPushButton(icon("mdi6.send", "white"), "Rispondi" if reply_to is not None else "Invia")
        self.send_button.setProperty("primary", True)
        self.send_button.clicked.connect(lambda _c=False: self.send())
        buttons = QHBoxLayout()
        buttons.addWidget(attach)
        buttons.addWidget(mention_button(self.mentions))
        buttons.addWidget(self.attached, 1)
        buttons.addWidget(self.clear_files)
        buttons.addWidget(self.team)
        if reply_to is not None:
            self.cancel_reply = QPushButton("Annulla")
            self.cancel_reply.setToolTip("Non rispondere a questo messaggio")
            self.cancel_reply.clicked.connect(lambda _c=False: discussion.answer(None))
            buttons.addWidget(self.cancel_reply)
        buttons.addWidget(self.send_button)
        layout.addLayout(buttons)
        if reply_to is None:
            note = QLabel("Il messaggio si salva subito nel progetto e arriva ai colleghi quando pubblichi e invii le "
                          "versioni.", objectName="muted")
            note.setWordWrap(True)
            layout.addWidget(note)
        self._set_files([])

    def _update(self):
        self.send_button.setEnabled(bool(self.text.toPlainText().strip() or self.files))

    def attach(self, paths=None):
        if paths is None:
            paths, _ = QFileDialog.getOpenFileNames(self, "Allega file al messaggio")
        files = list(self.files)
        for path in paths:
            path = Path(path)
            size = path.stat().st_size
            if size > d.MAX_ATTACHMENT:
                QMessageBox.warning(self, "Allega file", f"«{path.name}» è di {size / 1024 / 1024:.1f} MB: gli "
                                    f"allegati arrivano al massimo a {d.MAX_ATTACHMENT // 1024 // 1024} MB, perché "
                                    "restano in ogni copia del repository.")
                continue
            files.append((path.name, path.read_bytes()))
        self._set_files(files)

    def _set_files(self, files):
        self.files = files
        self.attached.setText(", ".join(name for name, _data in files))
        self.clear_files.setVisible(bool(files))
        self._update()

    def send(self):
        text = self.text.toPlainText().strip()
        if not text and not self.files:
            return None
        discussion = self.discussion
        model = discussion.project.model
        team = model.get(self.team.currentData()) if self.team.count() else None
        message = d.post(discussion.project, discussion.subject, discussion.user, text, team, self.reply_to,
                         self.files)
        discussion._saved(message)
        return message


class DiscussionCard(QWidget):
    """The discussion of `subject` for `user` (the account logged in). changed: a message written, changed,
    deleted or hidden, and saved."""
    changed = Signal()

    def __init__(self, project, subject, user, parent=None):
        super().__init__(parent)
        self.project, self.subject, self.user = project, subject, user
        self.setProperty("keepEnabled", True)  # also in a read-only sheet: writing here does not edit the sheet
        model = project.model
        self.new = {m.uuid for m in d.unread(model, subject, user, d.seen(project, subject))}
        d.mark_read(project, subject)
        messages = d.messages_of(model, subject)
        frame, self.body = card(f"Discussione · {len(messages)} {'messaggio' if len(messages) == 1 else 'messaggi'}"
                                + (f" · {len(self.new)} {'nuovo' if len(self.new) == 1 else 'nuovi'}"
                                   if self.new else ""))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(frame)
        self.closed = d.closed(model, subject)
        self.denied = d.write_denied(model, subject, user)
        published = project.repository.head_paths()
        self.published = {m.uuid for m in messages
                          if project._relative(project.element_file(m)) in published}
        self.list = QVBoxLayout()  # the messages, and the box of an answer under the message it answers
        self.list.setSpacing(8)
        self.body.addLayout(self.list)
        if not messages:
            empty = QLabel("Nessun messaggio: avvia la discussione scrivendo qui sotto." if not self.denied else
                           "Nessun messaggio.", objectName="muted")
            self.list.addWidget(empty)
        self.boxes = {}  # uuid of a message → its box (to reveal it, see ElementEditor.reveal)
        self.rows = []  # [(message, depth, row)] in the order shown
        for m, depth in d.thread(messages):
            if depth == 0 and self.rows:
                self.list.addSpacing(6)  # a new thread: a little apart from the one before
            row = self._row(m, depth)
            self.rows.append((m, depth, row))
            self.list.addWidget(row)
        self.reply_to, self.reply_box = None, None
        self.composer = None
        if self.denied:
            note = QLabel(self.denied, objectName="muted")
            note.setWordWrap(True)
            self.body.addWidget(note)
        else:
            self.body.addSpacing(6)
            self.composer = Composer(self)
            self.body.addWidget(self.composer)

    # --- the box being written: the answer if one is open, else the new message ---------------------------------------

    @property
    def active(self):
        if self.reply_box is not None:
            return self.reply_box
        if self.composer is None:
            raise AttributeError("la discussione è in sola lettura")
        return self.composer

    text = property(lambda self: self.active.text)
    team = property(lambda self: self.active.team)
    replying = property(lambda self: self.active.replying)
    send_button = property(lambda self: self.active.send_button)
    files = property(lambda self: self.active.files)

    def attach(self, paths=None):
        self.active.attach(paths)

    def send(self):
        return self.active.send()

    def answer(self, message):
        """Open the box to answer `message` right under it (and its answers); None: close it."""
        if self.reply_box is not None:
            holder = self.reply_box.parentWidget()
            holder.hide()
            self.list.removeWidget(holder)
            holder.deleteLater()
            self.reply_box = None
        self.reply_to = message
        if message is None or self.composer is None:
            return
        index = next((i for i, (m, _depth, _row) in enumerate(self.rows) if m.uuid == message.uuid), None)
        if index is None:
            return
        depth = self.rows[index][1]
        end = index
        while end + 1 < len(self.rows) and self.rows[end + 1][1] > depth:
            end += 1
        self.reply_box = Composer(self, message)
        holder = QWidget()
        line = QHBoxLayout(holder)
        line.setContentsMargins(min(depth + 1, MAX_DEPTH) * INDENT, 0, 0, 0)
        line.addWidget(self.reply_box)
        self.list.insertWidget(self.list.indexOf(self.rows[end][2]) + 1, holder)
        self.reply_box.text.setFocus()

    # --- the messages -------------------------------------------------------------------------------------------------

    def _row(self, m, depth):
        """The message at its place in the thread: moved right under the one it answers, joined to it by a line."""
        row = QWidget()
        line = QHBoxLayout(row)
        shown = min(depth, MAX_DEPTH)
        line.setContentsMargins(max(shown - 1, 0) * INDENT, 0, 0, 0)
        line.setSpacing(0)
        if shown:
            joint = QFrame()
            joint.setFixedWidth(INDENT)
            joint.setStyleSheet(f"QFrame {{ border: none; border-left: 2px solid {LINE}; margin-left: 28px; }}")
            line.addWidget(joint)
        line.addWidget(self._message(m, capped=depth > MAX_DEPTH), 1)
        return row

    def _message(self, m, capped=False):
        model = self.project.model
        hidden, da = m.get("hidden_by_da"), d.may_hide(model, self.user)
        unseen = m.uuid in self.new
        box = QFrame(objectName="message")
        box.setStyleSheet(f"QFrame#message {{ background: {NEW_BACKGROUND if unseen else 'white'}; "
                          f"border: 1px solid {NEW_BORDER if unseen else BORDER}; border-radius: 8px; }}")
        self.boxes[m.uuid] = box
        outer = QHBoxLayout(box)
        outer.setContentsMargins(12, 10, 12, 8)
        outer.setSpacing(10)
        team = model.get(m.get("team")) if m.get("team") else None
        author = m.get("author") or "Autore sconosciuto"
        outer.addWidget(Avatar(author, _team_key(team), 34, NO_ONE if m.get("deleted") or not m.get("author")
                               else None), 0, Qt.AlignTop)
        layout = QVBoxLayout()
        layout.setSpacing(4)
        outer.addLayout(layout, 1)
        # Who, for which team, when; what the message is (new, not published, an opinion, a reopening).
        head = QHBoxLayout()
        head.setSpacing(6)
        name = QLabel(author)
        name.setStyleSheet(f"font-weight: 700; color: {TEXT};")
        head.addWidget(name)
        if team is not None:
            head.addWidget(_chip(team.get("id") or team.get("name"), "#334155", "#EEF2F6", team.get("name") or ""))
        when = d.when(m.get("posted"))
        if m.get("edited") and not m.get("deleted"):
            when += f" · modificato il {d.when(m.get('edited'))}"
        stamp = QLabel(when, objectName="muted")
        head.addWidget(stamp)
        head.addStretch()
        if m.get("stance") and not m.get("deleted"):  # the opinion of a team asked for feedback by the DA
            fg, bg = STANCE_COLORS.get(m.get("stance"), (MUTED, "#F1F3F6"))
            head.addWidget(_chip(f"Parere: {m.get('stance')}", fg, bg,
                                 "Risposta alla richiesta di feedback della Design Authority"))
        elif m.get("reopen") in ro.LABELS and not m.get("deleted"):  # the reopening of the decision (model.reopening)
            fg, bg = ro.COLORS[m.get("reopen")]
            head.addWidget(_chip(ro.LABELS[m.get("reopen")], fg, bg,
                                 "Richiesta alla Design Authority di rimettere in discussione la decisione"
                                 if m.get("reopen") == ro.ASKED else
                                 "Risposta della Design Authority alla richiesta di riapertura"))
        if unseen:
            head.addWidget(_chip("Nuovo", "white", ACCENT, "Non l'avevi ancora letto"))
        if m.uuid not in self.published:
            head.addWidget(_chip("Non pubblicato", "#92400E", "#FEF3C7",
                                 "Salvato su questo PC: i colleghi lo ricevono quando pubblichi e invii le versioni"))
        layout.addLayout(head)
        answered = model.get(m.get("reply_to")) if m.get("reply_to") else None
        if answered is not None and capped:  # not moved under it: say whom it answers
            quote = QLabel(f"In risposta a {answered.get('author') or 'un messaggio'}: «"
                           f"{_short('messaggio eliminato' if answered.get('deleted') else answered.get('text'))}»",
                           objectName="muted")
            quote.setWordWrap(True)
            layout.addWidget(quote)
        if m.get("deleted"):
            text = QLabel("Messaggio eliminato dall'autore.", objectName="muted")
            text.setStyleSheet("font-style: italic;")
        elif hidden and not da:
            text = QLabel("Messaggio nascosto dalla Design Authority.", objectName="muted")
            text.setStyleSheet("font-style: italic;")
        else:
            text = QLabel(emphasized(m.get("text") or ""))  # the tags («@[FBK]») in bold
            text.setTextFormat(Qt.MarkdownText)
            if hidden:
                text.setStyleSheet(f"color: {MUTED};")
                text.setToolTip("Nascosto dalla Design Authority: gli altri non lo vedono")
        text.setWordWrap(True)
        text.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
        layout.addWidget(text)
        if not m.get("deleted") and not (hidden and not da):
            for path in m.get("attachments") or []:
                layout.addWidget(self._attachment(path))
        actions = QHBoxLayout()
        actions.setSpacing(2)
        if not m.get("deleted") and not self.denied:
            actions.addWidget(self._action("mdi6.reply-outline", "Rispondi", lambda _c=False, m=m: self.answer(m)))
        if d.may_change(model, m, self.user):
            actions.addWidget(self._action("mdi6.pencil-outline", "Modifica", lambda _c=False, m=m: self.change(m)))
            actions.addWidget(self._action("mdi6.trash-can-outline", "Elimina", lambda _c=False, m=m: self.remove(m)))
        if da and not m.get("deleted"):
            label = "Mostra" if hidden else "Nascondi"
            actions.addWidget(self._action("mdi6.eye-outline" if hidden else "mdi6.eye-off-outline", label,
                                           lambda _c=False, m=m: self.hide(m)))
        actions.addStretch()
        if actions.count() > 1:
            layout.addLayout(actions)
        return box

    @staticmethod
    def _action(name, text, slot):
        button = QToolButton(autoRaise=True)
        button.setIcon(icon(name, MUTED))
        button.setText(text)
        button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        button.setStyleSheet(f"QToolButton {{ color: {MUTED}; padding: 1px 6px; }}")
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(slot)
        return button

    def _attachment(self, path):
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        name = d.attachment_name(path)
        data = self.project.asset_data(path)
        size = f" ({len(data) / 1024:.0f} KB)" if data is not None else " (non disponibile su questo PC)"
        opened = QToolButton(autoRaise=True)
        opened.setIcon(icon("mdi6.paperclip"))
        opened.setText(name + size)
        opened.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        opened.setToolTip("Apri l'allegato")
        opened.setEnabled(data is not None)
        opened.clicked.connect(lambda _c=False: self.open_attachment(path))
        saved = QToolButton(autoRaise=True)
        saved.setIcon(icon("mdi6.content-save-outline"))
        saved.setToolTip("Salva l'allegato con nome…")
        saved.setEnabled(data is not None)
        saved.clicked.connect(lambda _c=False: self.save_attachment(path))
        line.addWidget(opened)
        line.addWidget(saved)
        line.addStretch()
        return row

    def open_attachment(self, path):
        """A copy of the file in the temporary folder, opened with its program."""
        data = self.project.asset_data(path)
        if data is None:
            return None
        target = Path(tempfile.gettempdir()) / "ATLAS-allegati" / Path(path).parent.name / d.attachment_name(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))
        return target

    def save_attachment(self, path, target=None):
        data = self.project.asset_data(path)
        if data is None:
            return None
        if target is None:
            target, _ = QFileDialog.getSaveFileName(self, "Salva l'allegato", d.attachment_name(path))
            if not target:
                return None
        Path(target).write_bytes(data)
        return target

    # --- the messages of the user, and of the others for the DA ---------------------------------------------------

    def change(self, message):
        text, ok = QInputDialog.getMultiLineText(self, "Modifica il messaggio", "Testo del messaggio:",
                                                 message.get("text") or "")
        if ok and text.strip() and text.strip() != (message.get("text") or ""):
            d.edit(self.project, message, text)
            self._saved(message)

    def remove(self, message):
        if QMessageBox.question(self, "Elimina il messaggio", "Eliminare il messaggio? Resta al suo posto come "
                                "«messaggio eliminato», senza testo e senza allegati.") != QMessageBox.Yes:
            return
        d.delete(self.project, message)
        self._saved(message)

    def hide(self, message):
        d.set_hidden(self.project, message, not message.get("hidden_by_da"))
        self._saved(message)

    def _saved(self, message):
        save_project(self, self.project, {message.uuid})  # alone: the changes in progress of the sheet are not saved
        d.mark_read(self.project, self.subject)
        self.changed.emit()
