"""The windows of the feedback of the teams on an ADR (see model.feedback): whom the Design Authority asks (the teams,
and optionally some of their members), the opinion of a team asked, the approval cancelled by the DA, the reopening
of a decision asked by a team and answered by the DA (see model.reopening); and the card of the sheet of the ADR that
shows the requests, who answered and how, and the approvals cancelled."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QMenu,
                               QHeaderView, QMessageBox, QPlainTextEdit, QPushButton, QRadioButton, QTableWidget,
                               QToolButton, QVBoxLayout)

from arcadia_tool.model import feedback as fb
from arcadia_tool.model import reopening as ro
from arcadia_tool.model.discussions import when
from arcadia_tool.ui.mentions import attach, mention_button
from arcadia_tool.ui.theme import MUTED, icon

TEAM, MEMBERS, REMOVE = range(3)


class FeedbackRequestDialog(QDialog):
    """Whom to ask for feedback: one row per team, with the members (none: the whole team). rows(), note()."""

    def __init__(self, model, adr, rows=None, note="", again=False, parent=None):
        super().__init__(parent)
        self.model = model
        self.setWindowTitle("Richiedi nuovo feedback" if again else "Richiesta feedback")
        self.resize(720, 420)
        self.teams = sorted(model.of_kind("team"), key=lambda t: (t.get("id") or t.get("name") or "").casefold())
        ident = " · ".join(t for t in (adr.get("id"), adr.get("title")) if t)
        intro = QLabel(f"<b>{ident}</b><br>Scegli i team a cui chiedere un parere prima della decisione. Per ogni "
                       "team puoi indicare alcuni membri: senza membri la richiesta va a tutto il team. I destinatari "
                       "ricevono una notifica quando l'ADR arriva sul loro ramo, e rispondono con «Esprimi parere…» "
                       "nella scheda dell'ADR.")
        intro.setWordWrap(True)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(("Team", "Membri", ""))
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(TEAM, QHeaderView.Stretch)
        header.setSectionResizeMode(MEMBERS, QHeaderView.Stretch)
        header.setSectionResizeMode(REMOVE, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        add = QPushButton(icon("mdi6.plus"), "Aggiungi team")
        add.clicked.connect(lambda _c=False: self.add_row())
        self.note = QPlainTextEdit(note or "")
        self.note.setPlaceholderText("Nota per i destinatari (facoltativa): cosa chiedete di valutare")
        self.note.setFixedHeight(70)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Richiedi")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(self.table, 1)
        row = QHBoxLayout()
        row.addWidget(add)
        row.addStretch()
        layout.addLayout(row)
        layout.addWidget(QLabel("Nota"))
        layout.addWidget(self.note)
        layout.addWidget(self.buttons)
        for r in rows or []:
            self.add_row(r.get("team"), r.get("members"))
        if not rows:
            self.add_row()
        self._update()

    def add_row(self, team=None, members=()):
        row = self.table.rowCount()
        self.table.insertRow(row)
        choice = QComboBox()
        choice.addItem("— scegli il team —", None)
        for t in self.teams:
            choice.addItem(fb.team_label(t), t.uuid)
        if team:
            choice.setCurrentIndex(max(choice.findData(team), 0))
        who = QToolButton()
        who.setPopupMode(QToolButton.InstantPopup)
        who.setToolButtonStyle(Qt.ToolButtonTextOnly)
        who.setMenu(QMenu(who))
        who.chosen = list(members or [])
        choice.currentIndexChanged.connect(lambda _i, c=choice, w=who: self._team_changed(c, w))
        remove = QToolButton(autoRaise=True)
        remove.setIcon(icon("mdi6.close"))
        remove.setToolTip("Togli il team")
        remove.clicked.connect(lambda _c=False, c=choice: self._remove(c))
        self.table.setCellWidget(row, TEAM, choice)
        self.table.setCellWidget(row, MEMBERS, who)
        self.table.setCellWidget(row, REMOVE, remove)
        self._fill_members(choice, who)
        self._update()

    def _remove(self, choice):
        for row in range(self.table.rowCount()):
            if self.table.cellWidget(row, TEAM) is choice:
                self.table.removeRow(row)
                break
        self._update()

    def _team_changed(self, choice, who):
        who.chosen = []
        self._fill_members(choice, who)
        self._update()

    def _fill_members(self, choice, who):
        menu = who.menu()
        menu.clear()
        names = fb.members_of(self.model, choice.currentData())
        who.chosen = [n for n in who.chosen if n in names]
        everyone = QAction("Tutto il team", menu, checkable=True, checked=not who.chosen)
        everyone.toggled.connect(lambda on, w=who, c=choice: on and self._set_members(c, w, []))
        menu.addAction(everyone)
        menu.addSeparator()
        for name in names:
            action = QAction(name, menu, checkable=True, checked=name in who.chosen)
            action.toggled.connect(lambda on, n=name, w=who, c=choice: self._toggle(c, w, n, on))
            menu.addAction(action)
        who.setEnabled(bool(choice.currentData()))
        who.setText("Tutto il team" if not who.chosen else ", ".join(who.chosen))
        who.setToolTip("I membri a cui chiedere il parere; nessuno: tutto il team" if names else
                       "Il team non ha membri nella sua scheda: la richiesta va al team")

    def _toggle(self, choice, who, name, on):
        chosen = [n for n in who.chosen if n != name] + ([name] if on else [])
        self._set_members(choice, who, chosen)

    def _set_members(self, choice, who, chosen):
        who.chosen = chosen
        self._fill_members(choice, who)

    def rows(self):
        result, seen = [], set()
        for row in range(self.table.rowCount()):
            team = self.table.cellWidget(row, TEAM).currentData()
            if team and team not in seen:
                seen.add(team)
                result.append({"team": team, "members": list(self.table.cellWidget(row, MEMBERS).chosen)})
        return result

    def note_text(self):
        return self.note.toPlainText().strip()

    def _update(self):
        ok = self.buttons.button(QDialogButtonBox.Ok)
        ok.setEnabled(bool(self.rows()))
        ok.setToolTip("" if self.rows() else "Scegli almeno un team")

    def accept(self):
        if not self.rows():
            return
        super().accept()


def ask_recipients(parent, model, adr, again=False):
    """The window to choose whom to ask: (rows, note), or None if cancelled. Filled with the recipients of the last
    request (again) or, the first time, with the teams receiving what the ADR proposes."""
    last = fb.last_request(adr)
    rows = fb.recipients(adr, last) if last is not None else fb.default_recipients(model, adr)
    dialog = FeedbackRequestDialog(model, adr, rows, again=again, parent=parent)
    if dialog.exec() != QDialog.Accepted:
        return None
    return dialog.rows(), dialog.note_text()


class OpinionDialog(QDialog):
    """The opinion of a member of a team asked for feedback: the stance and why. stance(), text()."""

    def __init__(self, model, adr, team, request, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Esprimi parere")
        self.resize(620, 380)
        ident = " · ".join(t for t in (adr.get("id"), adr.get("title")) if t)
        intro = QLabel(f"<b>{ident}</b><br>La Design Authority chiede il parere del team "
                       f"{fb.team_label(team)} (richiesta del {request.get('date') or '?'}).")
        intro.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        if request.get("note"):
            note = QLabel(f"«{request.get('note')}»", objectName="muted")
            note.setWordWrap(True)
            layout.addWidget(note)
        self.group = QButtonGroup(self)
        choices = QHBoxLayout()
        for stance in fb.STANCES:
            button = QRadioButton(stance)
            self.group.addButton(button)
            choices.addWidget(button)
        choices.addStretch()
        layout.addLayout(choices)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Motiva il parere (compare nella discussione dell'ADR). Con «@» menzioni la DA, "
                                     "un team o un suo membro.")
        self.mentions = attach(self.text, model)
        layout.addWidget(self.text, 1)
        row = QHBoxLayout()
        row.addWidget(mention_button(self.mentions))
        row.addStretch()
        layout.addLayout(row)
        note = QLabel("Il parere si salva subito come messaggio della discussione e arriva alla DA quando pubblichi e "
                      "invii le versioni del tuo ramo, e la DA lo integra.", objectName="muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Invia parere")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.group.buttonToggled.connect(lambda *_: self._update())
        self.text.textChanged.connect(self._update)
        self._update()

    def stance(self):
        button = self.group.checkedButton()
        return button.text() if button is not None else ""

    def message(self):
        return self.text.toPlainText().strip()

    def _update(self):
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(bool(self.stance() and self.message()))


def revert_widgets(layout, lines, notes):
    """What reopening the decision puts back (lines: [(text, done)], see model.adr.revert_preview) and what ATLAS does
    not put back (notes, see model.adr.revert_notes), added to the layout of a window."""
    for note in notes:
        label = QLabel(note)
        label.setWordWrap(True)
        label.setStyleSheet("color: #B42318;")
        layout.addWidget(label)
    back = [f"• {text}" for text, done in lines if done]
    kept = [f"• {text}" for text, done in lines if not done]
    text = ""
    if back:
        text += "Tornano come prima della decisione:\n" + "\n".join(back[:15]) + \
            (f"\n• e altre {len(back) - 15}" if len(back) > 15 else "")
    if kept:
        text += ("\n\n" if text else "") + "Restano come sono:\n" + "\n".join(kept[:10]) + \
            (" …" if len(kept) > 10 else "")
    if not text and not notes:
        text = "Nel modello non cambia nulla: si riapre solo la decisione."
    if text:
        preview = QLabel(text)
        preview.setWordWrap(True)
        preview.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(preview)


class RevertDialog(QDialog):
    """The approval cancelled: what goes back, and why (required). reason()."""

    def __init__(self, model, adr, lines, notes=(), parent=None):
        super().__init__(parent)
        self.setWindowTitle("Annulla approvazione")
        self.resize(620, 440)
        ident = " · ".join(t for t in (adr.get("id"), adr.get("title")) if t)
        layout = QVBoxLayout(self)
        intro = QLabel(f"<b>{ident}</b><br>L'ADR torna aperta («In revisione DA») e l'esito della DA viene tolto. "
                       "I team coinvolti ricevono una notifica quando l'ADR arriva sul loro ramo; la discussione si "
                       "riapre.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        revert_widgets(layout, lines, notes)
        layout.addWidget(QLabel("Motivo dell'annullamento (obbligatorio)"))
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Perché la DA annulla l'approvazione (es. parere contrario del team …)")
        layout.addWidget(self.text, 1)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Annulla approvazione")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.text.textChanged.connect(
            lambda: self.buttons.button(QDialogButtonBox.Ok).setEnabled(bool(self.reason())))
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(False)

    def reason(self):
        return self.text.toPlainText().strip()


def ask_revert(parent, model, previous):
    """The approval of `previous` (the ADR as it is, approved) cancelled: the reason, or None if cancelled."""
    from arcadia_tool.model.adr import revert_notes, revert_preview

    dialog = RevertDialog(model, previous, revert_preview(model, previous), revert_notes(model, previous), parent)
    return dialog.reason() if dialog.exec() == QDialog.Accepted else None


# --- the reopening of a decision (see model.reopening) ----------------------------------------------------------

class ReopenRequestDialog(QDialog):
    """A team asks to reopen a decided ADR: what reopening it would put back, and why (required). reason()."""

    def __init__(self, model, adr, parent=None):
        from arcadia_tool.model.adr import revert_notes, revert_preview

        super().__init__(parent)
        self.setWindowTitle("Richiedi riapertura")
        self.resize(640, 480)
        ident = " · ".join(t for t in (adr.get("id"), adr.get("title")) if t)
        decision = adr.get("status") or ""
        layout = QVBoxLayout(self)
        intro = QLabel(f"<b>{ident}</b> · decisione della DA: <b>{decision}</b><br>Chiedi alla Design Authority di "
                       "rimettere in discussione la decisione. Se la DA accetta, l'ADR torna «In revisione DA» e ciò "
                       "che la decisione ha applicato al modello torna com'era. La richiesta è un messaggio della "
                       "discussione dell'ADR: arriva alla DA quando integra il tuo ramo.")
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.RichText)
        layout.addWidget(intro)
        revert_widgets(layout, revert_preview(model, adr), revert_notes(model, adr))
        layout.addWidget(QLabel("Perché la decisione va rimessa in discussione (obbligatorio)"))
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Ad esempio: lo spostamento della clausola non tiene conto di … · «@» per "
                                     "menzionare")
        self.mentions = attach(self.text, model)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(mention_button(self.mentions))
        layout.addWidget(self.text, 1)
        layout.addLayout(row)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Invia richiesta")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.text.textChanged.connect(
            lambda: self.buttons.button(QDialogButtonBox.Ok).setEnabled(bool(self.reason())))
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(False)

    def reason(self):
        return self.text.toPlainText().strip()


class ReopenDecisionDialog(QDialog):
    """The DA answers the requests of reopening waiting: who asks and why, what reopening puts back; accept (the ADR
    reopened) or reject (why, required). accepted_reopening: True, False (rejected) or None; note()."""

    def __init__(self, model, adr, waiting, parent=None):
        from arcadia_tool.model.adr import revert_notes, revert_preview

        super().__init__(parent)
        self.accepted_reopening = None
        self.setWindowTitle("Valuta riapertura")
        self.resize(680, 560)
        ident = " · ".join(t for t in (adr.get("id"), adr.get("title")) if t)
        decision = adr.get("status") or ""
        layout = QVBoxLayout(self)
        asked = "<br>".join(
            f"• <b>{r.get('author') or 'Un membro'}</b>"
            + (f" ({model.label(model.get(r.get('team')))})" if r.get("team") and model.get(r.get("team")) else "")
            + f" <span style='color:{MUTED}'>{when(r.get('posted'))}</span>: {_html(r.get('text'))}" for r in waiting)
        intro = QLabel(f"<b>{ident}</b> · decisione della DA: <b>{decision}</b><br><br>"
                       f"{'Richiesta' if len(waiting) == 1 else 'Richieste'} di riapertura:<br>{asked}<br><br>"
                       "Accettando, l'ADR torna «In revisione DA», ciò che la decisione ha applicato al modello torna "
                       "com'era e la riapertura resta registrata nella scheda. Respingendo, la decisione resta.")
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.RichText)
        layout.addWidget(intro)
        revert_widgets(layout, revert_preview(model, adr), revert_notes(model, adr))
        layout.addWidget(QLabel("Risposta ai team (obbligatoria per respingere)"))
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Perché la DA accetta o respinge la riapertura · «@» per menzionare")
        self.mentions = attach(self.text, model)
        layout.addWidget(self.text, 1)
        self.buttons = QDialogButtonBox()
        self.accept_button = self.buttons.addButton("Accetta e riapri", QDialogButtonBox.AcceptRole)
        self.accept_button.setIcon(icon("mdi6.undo-variant", "white"))
        self.accept_button.setProperty("primary", True)
        self.reject_button = self.buttons.addButton("Respingi", QDialogButtonBox.ActionRole)
        self.reject_button.setIcon(icon("mdi6.close-circle-outline"))
        self.buttons.addButton("Chiudi", QDialogButtonBox.RejectRole)
        self.accept_button.clicked.connect(lambda: self._answer(True))
        self.reject_button.clicked.connect(lambda: self._answer(False))
        self.buttons.rejected.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(mention_button(self.mentions))
        row.addStretch()
        row.addWidget(self.buttons)
        layout.addLayout(row)
        self.text.textChanged.connect(self._update)
        self._update()

    def note(self):
        return self.text.toPlainText().strip()

    def _update(self):
        self.reject_button.setEnabled(bool(self.note()))
        self.reject_button.setToolTip("" if self.note() else "Scrivi prima perché la riapertura è respinta")

    def _answer(self, accept):
        if not accept and not self.note():
            return
        self.accepted_reopening = accept
        self.accept()


def _html(text):
    from html import escape
    return escape(" ".join((text or "").split()))


# --- the card of the sheet ----------------------------------------------------------------------------------------

def _badge(stance):
    fg, bg = fb.STANCE_COLORS.get(stance, (MUTED, "#F1F3F6"))
    return (f"<span style='color:{fg}; background:{bg}; font-weight:600'>&nbsp;{stance or 'in attesa'}&nbsp;</span>")


def feedback_html(model, adr):
    """The requests of feedback (the newest first), with who answered and how; the approvals cancelled. "" if none."""
    parts = []
    rows = fb.requests(adr)
    for i, request in enumerate(reversed(rows)):
        head = (f"<b>{'Richiesta in corso' if i == 0 else 'Richiesta precedente'}</b> del {request.get('date') or '?'}"
                + (f" · {request.get('by')}" if request.get("by") else ""))
        lines = [head]
        if request.get("note"):
            lines.append(f"<i>«{request.get('note')}»</i>")
        for recipient in fb.state(model, adr, request):
            who = fb.team_label(recipient.team) + ("" if recipient.members else " (tutto il team)")
            answers = ", ".join(f"{a.who} {_badge(a.stance)}" + (f" <span style='color:{MUTED}'>{when(a.when)}</span>"
                                                                 if a.when else "")
                                for a in recipient.answers) if recipient.members or any(
                a.stance for a in recipient.answers) else _badge("")
            lines.append(f"• {who}: {answers}")
        parts.append("<br>".join(lines))
    for request in reversed(ro.requests(model, adr)):
        answer = ro.answer_of(model, adr, request)
        team = model.get(request.get("team")) if request.get("team") else None
        state = answer.get("reopen") if answer is not None else (
            ro.ASKED if ro.reopenable(adr) else "superata dalla riapertura")
        fg, bg = ro.COLORS.get(state, (MUTED, "#F1F3F6"))
        label = {ro.ASKED: "in attesa della DA"}.get(state, state.lower() if state in ro.COLORS else state)
        line = (f"<b>Richiesta di riapertura</b> del {when(request.get('posted'))} da "
                f"{request.get('author') or 'un membro'}" + (f" ({fb.team_label(team)})" if team is not None else "")
                + f" <span style='color:{fg}; background:{bg}; font-weight:600'>&nbsp;{label}&nbsp;</span>"
                + f"<br><i>«{_html(request.get('text'))}»</i>")
        if answer is not None:
            line += f"<br>Risposta di {answer.get('author') or 'DA'}: {_html(answer.get('text'))}"
        parts.append(line)
    for revert in reversed(adr.get("approval_reverts") or []):
        parts.append(f"<b>Approvazione annullata</b> il {revert.get('date') or '?'}"
                     + (f" da {revert.get('by')}" if revert.get("by") else "")
                     + (f" (esito «{revert.get('decision')}»)" if revert.get("decision") else "")
                     + f": {revert.get('reason') or ''}")
    return "<br><br>".join(parts)


def feedback_card(model, adr):
    """A label with the requests and the approvals cancelled, or None if the ADR has none."""
    html = feedback_html(model, adr)
    if not html:
        return None
    label = QLabel(html)
    label.setTextFormat(Qt.RichText)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return label


def confirm_status_change(parent, project, user, previous, adr):
    """The status of an ADR changed from `previous` to `adr` (not yet in the model): only the DA asks for feedback,
    approves, cancels an approval (see teams.status_denied); asking for feedback the first time, whom to ask (written
    in `adr`); cancelling an approval, why (written in `adr`; what it applied is put back on saving, see
    model.adr.revert_decision). True: the change is to save."""
    from arcadia_tool.model.adr import reopened_decision, record_revert
    from arcadia_tool.model.teams import status_denied

    if adr.kind != "adr" or previous is None:
        return True
    model = project.model
    denied = status_denied(model, user, "adr", previous.get("status"), adr.get("status"))
    if denied:
        QMessageBox.information(parent, "Stato dell'ADR", denied)
        return False
    if fb.needs_request(previous, adr):
        chosen = ask_recipients(parent, model, adr)
        if chosen is None:
            return False
        fb.add_request(adr, chosen[0], chosen[1], by=getattr(user, "full_name", "") or "")
    if reopened_decision(previous, adr):
        reason = ask_revert(parent, model, previous)
        if reason is None:
            return False
        record_revert(adr, getattr(user, "full_name", "") or "", reason,
                      decision=previous.get("status"))
    return True
