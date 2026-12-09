"""The feedback the Design Authority asks the teams for before deciding on an ADR («Richiesta feedback»), the approval
cancelled by the DA, the tags (@) in the observations of the DA and in the discussions: model, notifications,
permissions, the integration of a team branch into the main one, the sheet."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from arcadia_tool.model import discussions as d
from arcadia_tool.model import feedback as fb
from arcadia_tool.model import notifications as n
from arcadia_tool.model.adr import (FEEDBACK, OPEN, approve_derived, approve_reallocation, outcome, record_revert,
                                    revertible)
from arcadia_tool.model.mentions import candidates, labels, tags_user
from arcadia_tool.model.schema import ADR_DERIVED, ADR_NEW_DOMAIN, ADR_SECTION
from arcadia_tool.model.teams import edit_denied, status_denied
from arcadia_tool.storage.project import Project

ANNA, MARIO, GIULIA, LUCA = "a" * 32, "b" * 32, "d" * 32, "c" * 32


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def user(account, name):
    return SimpleNamespace(id=account, full_name=name)


anna, mario, giulia, luca = (user(ANNA, "Anna Bianchi"), user(MARIO, "Mario Rossi"), user(GIULIA, "Giulia Verdi"),
                             user(LUCA, "Luca Guglielmo"))


def project(tmp_path):
    p = Project.create(tmp_path / "p", "Prova")
    t1 = p.new_element("team", id="T1", name="RFI", design_authority=True,
                       members=[{"name": "Anna Bianchi", "account": ANNA}])
    t2 = p.new_element("team", id="T2", name="FBK", members=[{"name": "Mario Rossi", "account": MARIO},
                                                             {"name": "Giulia Verdi", "account": GIULIA}])
    t3 = p.new_element("team", id="T3", name="UniMiB", members=[{"name": "Luca Guglielmo", "account": LUCA}])
    df1 = p.new_element("domain", id="DF01", name="Trackside", team=t3.uuid)
    df4 = p.new_element("domain", id="DF04", name="Track Description", team=t2.uuid)
    section = p.new_element("requirement", id="3.10.1", item_type="Sezione", sequence=1, primary_domain=df1.uuid)
    clause = p.new_element("requirement", id="3.10.1.3", item_type="Requisito", sequence=2, parent=section.uuid,
                           text="Una clausola")
    adr = p.new_element("adr", id="ADR-044", title="Spostamento 3.10.1.3", adr_type=ADR_SECTION, status="Proposta",
                        proposer=t3.uuid, proposer_member="Luca Guglielmo", realloc_item=[clause.uuid],
                        primary_proposed=df4.uuid)
    p.save()
    return p, dict(t1=t1, t2=t2, t3=t3, df1=df1, df4=df4, section=section, clause=clause, adr=adr)


def asked(p, who):
    return [x for x in n.collect(p, who) if x.event == n.FEEDBACK]


def test_the_da_asks_the_destination_team_and_its_members_answer(tmp_path):
    p, e = project(tmp_path)
    adr, model = e["adr"], p.model
    assert FEEDBACK in OPEN and outcome(adr) == "Attiva"
    rows = fb.default_recipients(model, adr)
    assert rows == [{"team": e["t2"].uuid, "members": []}]  # the team of the domain proposed, the whole team
    previous = adr.copy()
    assert fb.needs_request(previous, _with(adr, status=FEEDBACK))
    key = fb.add_request(adr, rows, "Il dominio è d'accordo?", by="Anna Bianchi")
    p.update(adr, previous)
    assert adr.get("status") == FEEDBACK and fb.last_request(adr)["request"] == key
    assert not fb.needs_request(previous, adr)  # it has its request
    # The whole team is asked: both its members, not the others.
    for who in (mario, giulia):
        told = asked(p, who)
        assert [(x.ident, x.unread, x.scopes) for x in told] == [("ADR-044", True, {n.TEAM})]
        assert "Il dominio è d'accordo?" in told[0].detail
    assert not asked(p, luca) and not asked(p, anna)
    assert fb.may_answer(model, adr, mario) and not fb.may_answer(model, adr, luca)
    # Opening the ADR does not read the request: it waits for the answer.
    n.adr_opened(p, mario, adr)
    assert asked(p, mario)[0].unread
    message = fb.answer(p, adr, mario, "Contrario", "Il dominio non gestisce la clausola. @[RFI]")
    assert message.get("stance") == "Contrario" and message.get("feedback_request") == key
    assert not asked(p, mario) and not asked(p, giulia)  # the team has answered
    state = fb.state(model, adr, fb.last_request(adr))
    assert [(r.team.uuid, [(a.who, a.stance) for a in r.answers], r.complete) for r in state] == \
        [(e["t2"].uuid, [("Mario Rossi", "Contrario")], True)]
    # The DA is told the opinion (and the tag of its team).
    told = [x for x in n.collect(p, anna) if x.event == n.MESSAGE]
    assert told and told[0].detail.startswith("Parere (Contrario) di Mario Rossi · ha menzionato il tuo team")
    with pytest.raises(ValueError):
        fb.answer(p, adr, luca, "Favorevole", "Non sono tra i destinatari")
    p.close()


def _with(element, **values):
    copy = element.copy()
    for name, value in values.items():
        copy.set(name, value)
    return copy


def test_members_named_and_a_new_request(tmp_path):
    p, e = project(tmp_path)
    adr, model = e["adr"], p.model
    previous = adr.copy()
    fb.add_request(adr, [{"team": e["t2"].uuid, "members": ["Giulia Verdi"]},
                         {"team": e["t3"].uuid, "members": []}], by="Anna Bianchi")
    p.update(adr, previous)
    assert not asked(p, mario)  # not named
    assert [x.scopes for x in asked(p, giulia)] == [{n.TEAM, n.PERSONAL}] and asked(p, luca)
    fb.answer(p, adr, giulia, "Favorevole", "Va bene")
    assert not asked(p, giulia)
    # The DA asks again (e.g. after changing the ADR): the request is new, the notification again.
    previous = adr.copy()
    adr.set("status", "In revisione DA")
    second = fb.add_request(adr, [{"team": e["t2"].uuid, "members": []}], "Dopo la modifica", by="Anna Bianchi")
    p.update(adr, previous)
    assert adr.get("status") == FEEDBACK and [r["request"] for r in fb.requests(adr)][-1] == second
    assert asked(p, giulia) and asked(p, mario)  # the new request: the earlier answer does not count
    assert not asked(p, luca)  # no longer asked
    assert len(fb.requests(adr)) == 2 and len(adr.get("feedback_recipients")) == 3  # the earlier ones kept
    p.close()


def test_only_the_da_asks_for_feedback_approves_and_reopens(tmp_path):
    p, e = project(tmp_path)
    model = p.model
    assert status_denied(model, mario, "adr", "Proposta", FEEDBACK)
    assert status_denied(model, mario, "adr", "Revisionato DA", "Decisa")
    assert status_denied(model, mario, "adr", "Decisa", "Proposta")  # cancelling the approval
    assert status_denied(model, mario, "adr", FEEDBACK, "Proposta")
    assert not status_denied(model, mario, "adr", "Proposta", "In revisione DA")
    assert not any(status_denied(model, anna, "adr", a, b) for a, b in (("Proposta", FEEDBACK),
                                                                        ("Decisa", "Proposta")))
    for name in ("feedback_requests", "feedback_recipients", "approval_reverts", "da_notes"):
        assert edit_denied(model, mario, "adr", name) and not edit_denied(model, anna, "adr", name)
    p.close()


def test_the_approval_cancelled_puts_back_the_model_and_is_told(tmp_path):
    p, e = project(tmp_path)
    adr = e["adr"]
    n.collect(p, luca)  # the decisions there are taken as seen
    approve_reallocation(p, adr)
    assert e["clause"].get("primary_domain") == e["df4"].uuid and revertible(adr)
    told = [x for x in n.collect(p, luca) if x.subject == adr.uuid and x.unread]
    for x in told:
        n.mark_read(p, luca, x)
    previous = adr.copy()
    record_revert(adr, "Anna Bianchi", "Parere contrario del team FBK")
    adr.set("status", "In revisione DA")
    p.update(adr, previous)
    assert not e["clause"].get("primary_domain")  # back to its section
    assert outcome(adr) == "Attiva" and not revertible(adr)
    assert adr.get("approval_reverts")[0]["reason"] == "Parere contrario del team FBK"
    assert adr.get("approval_reverts")[0]["decision"] == "Decisa"
    told = [x for x in n.collect(p, luca) if x.event == n.DECISION and x.unread]
    assert [x.detail for x in told] == ["La DA ha annullato l'approvazione: Parere contrario del team FBK · "
                                        "In revisione DA"]
    # A new domain too (since 0.22.0: its sections go back, the domain created is deleted if unused).
    assert revertible(p.new_element("adr", adr_type=ADR_NEW_DOMAIN, status="Decisa"))
    p.close()


def test_the_assignment_of_derived_requirements_cancelled(tmp_path):
    p = Project.create(tmp_path / "p", "Prova")
    d1, d2 = p.new_element("domain", name="Odometria"), p.new_element("domain", name="Radio")
    clause = p.new_element("requirement", id="3.4.1.3", item_type="Requisito", text="Una clausola")
    sf = p.new_element("system_function", name="Stimare la velocità", domain=d1.uuid)
    derived = p.new_element("derived_requirement", parent=clause.uuid, obligation="Stima.", system_function=[sf.uuid])
    adr = p.new_element("adr", adr_type=ADR_DERIVED, status="Proposta", derived_items=[derived.uuid],
                        derived_domain_proposed=d2.uuid)
    approve_derived(p, adr)
    assert derived.get("domain") == d2.uuid and derived.get("domain_adr") == adr.uuid
    previous = adr.copy()
    adr.set("status", "Proposta")
    p.update(adr, previous)
    assert derived.get("domain") == d1.uuid and not derived.get("domain_adr")
    assert not adr.get("derived_applied") and not adr.get("derived_before")


def test_tags_in_the_observations_of_the_da_and_in_the_discussions(tmp_path):
    p, e = project(tmp_path)
    adr, model = e["adr"], p.model
    assert labels("Vedi @[FBK] e @\\[Luca Guglielmo\\]") == ["FBK", "Luca Guglielmo"]  # also from Markdown
    names = {c.label for c in candidates(model)}
    assert {"Design Authority", "T1", "T2", "T3", "Mario Rossi", "Luca Guglielmo"} <= names
    assert tags_user(model, "@[T2] chiarisca", mario) == "team"
    assert tags_user(model, "@[FBK] chiarisca", giulia) == "team"
    assert tags_user(model, "@[mario rossi] chiarisca", mario) == "personal"
    assert tags_user(model, "@[Design Authority]", anna) == "team" and not tags_user(model, "@[T2]", luca)
    previous = adr.copy()
    adr.set("da_notes", "Chiedo a @[Mario Rossi] di precisare.")
    p.update(adr, previous)
    tagged = [x for x in n.collect(p, mario) if x.event == n.MENTION]
    assert [(x.unread, x.scopes) for x in tagged] == [(True, {n.PERSONAL})]
    assert not [x for x in n.collect(p, giulia) if x.event == n.MENTION]
    n.adr_opened(p, mario, adr)  # opening the ADR reads the tag
    assert not [x for x in n.collect(p, mario) if x.event == n.MENTION and x.unread]
    previous = adr.copy()
    adr.set("da_notes", "Chiedo a @[Mario Rossi] di precisare entro venerdì.")  # changed: told again
    p.update(adr, previous)
    assert [x for x in n.collect(p, mario) if x.event == n.MENTION and x.unread]
    # A tag in another text of the ADR (the reason of the reallocation, written by the proposing team).
    previous = adr.copy()
    adr.set("realloc_reason", "Concordato con @[T2].")
    p.update(adr, previous)
    told = [x for x in n.collect(p, giulia) if x.event == n.MENTION]
    assert len(told) == 1 and "Ha menzionato il tuo team in «Motivazione" in told[0].detail
    # A message tagging a team not otherwise concerned by the ADR (here the DA writes, Luca's team proposed it):
    # its members are told.
    other = p.new_element("adr", id="ADR-050", title="Altro", adr_type=ADR_SECTION, status="Proposta",
                          proposer=e["t2"].uuid, realloc_item=[e["clause"].uuid], primary_proposed=e["df4"].uuid)
    d.post(p, other, mario, "Serve il parere di @[Luca Guglielmo]")
    told = [x for x in n.collect(p, luca) if x.event == n.MESSAGE and x.subject == other.uuid]
    assert told and told[0].scopes == {n.MESSAGES, n.PERSONAL} and "ti ha menzionato" in told[0].detail
    p.close()


def test_the_answers_and_the_cancellation_on_a_team_branch_reach_the_main_one(tmp_path):
    """The DA asks on main; on the branch of the team (where the request arrives with the propagation) the team
    answers and the DA cancels an approval; integrated into main, everything arrives."""
    from arcadia_tool.storage.merge import merge_files, merged_model

    p, e = project(tmp_path)
    adr, other = e["adr"], p.new_element("adr", id="ADR-045", title="Altra", adr_type=ADR_SECTION,
                                          status="Proposta", proposer=e["t3"].uuid,
                                          realloc_item=[e["section"].uuid], primary_proposed=e["df4"].uuid)
    previous = adr.copy()
    fb.add_request(adr, fb.default_recipients(p.model, adr), by="Anna Bianchi")
    p.update(adr, previous)
    approve_reallocation(p, other)
    p.save()
    base = _files(p)
    # The branch of the team: the answer, and the approval of the other ADR cancelled by the DA.
    fb.answer(p, adr, mario, "Favorevole", "D'accordo")
    previous = other.copy()
    record_revert(other, "Anna Bianchi", "Da rivedere")
    other.set("status", "In revisione DA")
    p.update(other, previous)
    p.save()
    team = _files(p)
    result = merge_files(base, base, team)  # main unchanged meanwhile
    assert not result.conflicts
    merged = merged_model(result.files)
    adr_main, other_main = merged.get(adr.uuid), merged.get(other.uuid)
    replies = fb.answers(merged, adr_main, fb.last_request(adr_main))
    assert [(m.get("author"), m.get("stance")) for m in replies] == [("Mario Rossi", "Favorevole")]
    assert other_main.get("status") == "In revisione DA" and other_main.get("approval_reverts")
    assert not merged.get(e["section"].uuid).get("primary_domain") or \
        merged.get(e["section"].uuid).get("primary_domain") == e["df1"].uuid  # its domain back
    p.close()


def _files(p):
    """The content of the project as committed: {relative path: bytes}."""
    root = p.path
    return {str(f.relative_to(root)).replace(os.sep, "/"): f.read_bytes()
            for f in root.rglob("*") if f.is_file() and ".git" not in f.parts and ".arcadia" not in f.parts}


def test_the_sheet_asks_whom_on_saving_and_shows_the_buttons(app, tmp_path, monkeypatch):
    from arcadia_tool.ui import feedback as ui
    from arcadia_tool.ui.element_editor import ElementEditor

    p, e = project(tmp_path)
    adr = e["adr"]
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: QMessageBox.Ok)
    editor = ElementEditor()
    editor.approver = lambda: "Anna Bianchi"
    editor.user_of = lambda: anna
    editor.edit_denied = lambda kind, field=None: edit_denied(p.model, anna, kind, field)
    editor.edit(p, adr)
    editor.start_editing()
    editor.draft.set("status", FEEDBACK)
    editor.dirty = True
    # Cancelled: not saved, the sheet stays in edit mode.
    monkeypatch.setattr(ui, "ask_recipients", lambda *a, **k: None)
    assert editor.save_changes() is False and editor.editing and adr.get("status") == "Proposta"
    monkeypatch.setattr(ui, "ask_recipients", lambda parent, model, a, again=False:
                        ([{"team": e["t2"].uuid, "members": ["Mario Rossi"]}], "Parere?"))
    editor.save_changes()
    assert adr.get("status") == FEEDBACK and fb.recipients(adr, fb.last_request(adr)) == \
        [{"team": e["t2"].uuid, "members": ["Mario Rossi"]}]
    texts = [b.text() for b in editor._feedback_buttons(adr)]
    assert texts == ["Richiedi nuovo feedback…"]
    # A member of a team not of the DA: no button of the DA; Mario, asked: «Esprimi parere…».
    editor.approver = lambda: None
    editor.user_of = lambda: mario
    assert [b.text() for b in editor._feedback_buttons(adr)] == ["Esprimi parere…"]
    editor.user_of = lambda: giulia
    assert editor._feedback_buttons(adr) == []
    # A member who is not of the DA may not set «Decisa».
    refused = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: refused.append(a[2]) or QMessageBox.Ok)
    editor.edit_denied = lambda kind, field=None: edit_denied(p.model, giulia, kind, field)
    editor.start_editing()
    editor.draft.set("status", "Decisa")
    editor.dirty = True
    assert editor.save_changes() is False and "Design Authority" in refused[0]
    assert adr.get("status") == FEEDBACK
    p.close()


def test_the_window_of_the_recipients(app, tmp_path):
    p, e = project(tmp_path)
    dialog = ui_dialog(p, e)
    assert dialog.rows() == [{"team": e["t2"].uuid, "members": []}]
    who = dialog.table.cellWidget(0, 1)
    giulia_action = next(a for a in who.menu().actions() if a.text() == "Giulia Verdi")
    giulia_action.setChecked(True)
    assert dialog.rows() == [{"team": e["t2"].uuid, "members": ["Giulia Verdi"]}]
    assert who.text() == "Giulia Verdi"
    dialog.add_row(e["t3"].uuid)
    assert [r["team"] for r in dialog.rows()] == [e["t2"].uuid, e["t3"].uuid]
    dialog._remove(dialog.table.cellWidget(0, 0))
    assert dialog.rows() == [{"team": e["t3"].uuid, "members": []}]
    dialog._remove(dialog.table.cellWidget(0, 0))
    from PySide6.QtWidgets import QDialogButtonBox
    assert not dialog.buttons.button(QDialogButtonBox.Ok).isEnabled()  # at least one team
    p.close()


def ui_dialog(p, e):
    from arcadia_tool.ui.feedback import FeedbackRequestDialog
    return FeedbackRequestDialog(p.model, e["adr"], fb.default_recipients(p.model, e["adr"]))


def test_the_completer_writes_the_tag(app, tmp_path):
    from PySide6.QtTest import QTest

    from arcadia_tool.ui.mentions import attach
    from arcadia_tool.ui.rich_text import RichTextEdit

    p, e = project(tmp_path)
    box = RichTextEdit("")
    box.show()
    completer = attach(box, p.model)
    shown = []
    QTest.keyClicks(box.editor, "Chiedo a ")
    for key in "@Gi":  # typed: the list opens at «@» and narrows to who matches what follows
        QTest.keyClicks(box.editor, key)
        app.processEvents()
        shown.append((completer.completer.popup().isVisible(), completer.completer.completionCount()))
    assert shown[0] == (True, len(candidates(p.model)))
    assert shown[-1] == (True, 1) and completer._prefix() == "Gi"
    from PySide6.QtCore import Qt
    QTest.keyClick(completer.completer.popup(), Qt.Key_Return)  # Invio: the one selected (the first), no new line
    assert box.editor.toPlainText() == "Chiedo a @[Giulia Verdi] "
    QTest.keyClicks(box.editor, "e @")
    app.processEvents()
    popup = completer.completer.popup()
    for _ in range(20):  # down past the last one: it stays on it
        QTest.keyClick(popup, Qt.Key_Down)
    QTest.keyClick(popup, Qt.Key_Return)
    assert box.editor.toPlainText() == "Chiedo a @[Giulia Verdi] e @[Luca Guglielmo] "
    assert not completer.completer.popup().isVisible()
    # Deleted here, with the list of the completer (a window of its own, deleted with it, not alone at the end).
    from PySide6.QtCore import QCoreApplication, QEvent
    box.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    p.close()


def test_a_tag_leads_from_the_notifications_to_where_it_is(app, tmp_path):
    """The notifications of a tag (in a text of the ADR, in a message) open the sheet at the field or the message,
    highlighted."""
    from arcadia_tool.ui.element_editor import ElementEditor
    from arcadia_tool.ui.notifications import NotificationsDialog

    p, e = project(tmp_path)
    adr = e["adr"]
    previous = adr.copy()
    adr.set("realloc_reason", "Concordato con @[Giulia Verdi].")
    p.update(adr, previous)
    message = d.post(p, adr, luca, "Ne parlo con @[Giulia Verdi]")
    tags = {x.kind: x for x in n.collect(p, giulia) if x.kind.startswith("Menzione")}
    assert tags["Menzione"].target == "realloc_reason" and {n.PERSONAL} <= tags["Menzione"].scopes
    assert tags["Menzione (messaggio)"].target == f"msg:{message.uuid}"
    assert "ti ha menzionato" in tags["Menzione (messaggio)"].detail
    dialog = NotificationsDialog(p, giulia)
    opened = []
    dialog.open_requested.connect(lambda uuid, target: opened.append((uuid, target)))
    row = next(dialog.tree.topLevelItem(i) for i in range(dialog.tree.topLevelItemCount())
               if dialog.tree.topLevelItem(i).text(3) == "Menzione (messaggio)")
    dialog.open(row)
    assert opened == [(adr.uuid, f"msg:{message.uuid}")]
    editor = ElementEditor()
    editor.user_of = lambda: giulia
    editor.resize(900, 700)
    editor.show()
    editor.edit(p, adr)
    for target, widget in ((f"msg:{message.uuid}", editor.widgets["@discussion"].boxes[message.uuid]),
                           ("realloc_reason", editor.widgets["realloc_reason"])):
        editor.highlight = None
        editor.reveal(target)
        app.processEvents()
        app.processEvents()
        assert editor.highlight is not None and editor.highlight.geometry().intersects(
            editor.highlight.parentWidget().rect())
        assert editor.highlight.geometry().contains(
            widget.mapTo(editor.widget(), widget.rect().center()))
    editor.close()
    p.close()
