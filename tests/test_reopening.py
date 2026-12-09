"""The reopening of a decided ADR asked by a team (the DA too), answered by the Design Authority (see model.reopening):
accepted, what the decision applied to the model is put back by the type of the ADR (see model.adr.revert_decision)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from arcadia_tool.model import notifications as n
from arcadia_tool.model import reopening as ro
from arcadia_tool.model.adr import (DECIDED, IN_REVIEW, approve_new_domain, approve_reallocation, created_domain_fate,
                                    revert_notes, revert_preview)
from arcadia_tool.model.schema import (ADR_FUNCTION, ADR_MERGE_DOMAINS, ADR_NEW_DOMAIN, ADR_SECTION)
from arcadia_tool.storage.project import Project
from test_feedback import ANNA, GIULIA, LUCA, MARIO, _files, anna, giulia, luca, mario, project


def decided_reallocation(p, e):
    approve_reallocation(p, e["adr"])
    p.save()
    assert e["clause"].get("primary_domain") == e["df4"].uuid
    return e["adr"]


def test_a_team_asks_the_da_accepts_and_the_clause_goes_back(tmp_path):
    """The example of the request: a clause moved by a decided reallocation goes back to the domain it was moved
    from when the reopening is accepted."""
    p, e = project(tmp_path)
    n.collect(p, luca)  # the decisions there are taken as seen
    adr = decided_reallocation(p, e)
    for x in n.collect(p, luca):
        n.mark_read(p, luca, x)
    assert ro.request_denied(p.model, adr, mario) is None
    request = ro.ask(p, adr, mario, "Il team non era d'accordo sullo spostamento")
    assert ro.pending(p.model, adr) == [request] and request.get("reopen") == ro.ASKED
    assert "già chiesto" in ro.request_denied(p.model, adr, mario)  # once, until the DA answers
    assert ro.request_denied(p.model, adr, luca) is None  # another team may ask too
    # The DA is told; the request keeps waiting until answered.
    told = [x for x in n.collect(p, anna) if x.kind == "Riapertura (ADR)"]
    assert told and told[0].unread and "Richiesta di riapertura" in told[0].detail
    with pytest.raises(ValueError):
        ro.decide(p, adr, mario, True)  # only the DA answers
    assert [text for text, _done in revert_preview(p.model, adr)] == ["3.10.1.3 → DF01 Trackside"]
    written, changed = ro.decide(p, adr, anna, True, "Rivediamo con i team")
    assert adr.get("status") == IN_REVIEW and not adr.get("realloc_applied")
    assert e["clause"].get("primary_domain") in (None, e["df1"].uuid)  # back to the domain of its section
    assert e["clause"] in changed
    assert [m.get("reopen") for m in written] == [ro.ACCEPTED] and written[0].get("reply_to") == request.uuid
    revert = adr.get("approval_reverts")[-1]
    assert revert["by"] == "Anna Bianchi" and "Mario Rossi" in revert["reason"] and "Rivediamo" in revert["reason"]
    assert not ro.pending(p.model, adr) and "decisa" in ro.request_denied(p.model, adr, luca)
    # The team that asked is told the answer, the teams concerned the approval cancelled.
    answer = [x for x in n.collect(p, mario) if x.kind == "Riapertura (ADR)" and x.message == written[0].uuid]
    assert answer and "accettato" in answer[0].detail
    told = [x for x in n.collect(p, luca) if x.event == n.DECISION and x.unread]
    assert told and "ha annullato l'approvazione: Riapertura richiesta da Mario Rossi" in told[0].detail
    p.close()


def test_the_da_rejects_saying_why(tmp_path):
    p, e = project(tmp_path)
    adr = decided_reallocation(p, e)
    ro.ask(p, adr, luca, "Riconsiderare")
    with pytest.raises(ValueError):
        ro.decide(p, adr, anna, False, "")  # why, required
    written, changed = ro.decide(p, adr, anna, False, "La decisione resta valida")
    assert adr.get("status") == DECIDED and e["clause"].get("primary_domain") == e["df4"].uuid and not changed
    assert written[0].get("reopen") == ro.REJECTED and not ro.pending(p.model, adr)
    assert ro.request_denied(p.model, adr, luca) is None  # may ask again
    p.close()


def test_who_may_ask(tmp_path):
    from types import SimpleNamespace

    p, e = project(tmp_path)
    adr = e["adr"]
    assert "decisa" in ro.request_denied(p.model, adr, mario)  # still open
    adr = decided_reallocation(p, e)
    stranger = SimpleNamespace(id="f" * 32, full_name="Nessuno")
    assert "membri dei team" in ro.request_denied(p.model, adr, stranger)
    assert ro.request_denied(p.model, adr, anna) is None  # the DA too
    p.close()


def test_a_rejection_reconsidered(tmp_path):
    p, e = project(tmp_path)
    adr = e["adr"]
    previous = adr.copy()
    adr.set("status", "Respinta")
    p.update(adr, previous)
    assert adr.get("decision_date") and ro.reopenable(adr)
    assert revert_notes(p.model, adr) and not revert_preview(p.model, adr)
    ro.ask(p, adr, luca, "Ora ci sono nuovi elementi")
    ro.decide(p, adr, anna, True)
    assert adr.get("status") == IN_REVIEW and not adr.get("decision_date")
    assert adr.get("approval_reverts")[-1]["decision"] == "Respinta"
    assert e["clause"].get("primary_domain") is None  # nothing was applied, nothing changes
    p.close()


def new_domain_adr(p, e):
    e["df4"].set("id", "DF02")  # numbered without gaps, as in a project: the domain created is the last one
    adr = p.new_element("adr", id="ADR-060", title="Nuovo dominio", adr_type=ADR_NEW_DOMAIN, status="Proposta",
                        new_domain_name="Radio", mission_proposed="Gestire la radio",
                        sections_allocated=[e["section"].uuid], team_proposed=e["t2"].uuid)
    domain, _changed = approve_new_domain(p, adr)
    assert e["section"].get("primary_domain") == domain.uuid
    return adr, domain


def test_a_new_domain_reopened_gives_back_its_sections_and_is_deleted(tmp_path):
    p, e = project(tmp_path)
    adr, domain = new_domain_adr(p, e)
    assert created_domain_fate(p.model, adr) == (domain, [])
    lines = revert_preview(p.model, adr)
    assert lines[0] == ("3.10.1 → DF01 Trackside", True) and "viene eliminato" in lines[-1][0]
    ro.ask(p, adr, mario, "Il dominio non serve")
    ro.decide(p, adr, anna, True)
    assert e["section"].get("primary_domain") == e["df1"].uuid  # back
    assert p.model.get(domain.uuid) is None and not adr.get("created_domain")
    assert domain.uuid not in (e["t2"].get("domains") or [])
    p.close()


def test_a_new_domain_already_used_stays(tmp_path):
    p, e = project(tmp_path)
    adr, domain = new_domain_adr(p, e)
    p.new_element("system_function", id="SF-01", name="Trasmettere", domain=domain.uuid)
    _domain, reasons = created_domain_fate(p.model, adr)
    assert reasons and "funzioni" in reasons[0]
    ro.ask(p, adr, mario, "Rivedere")
    ro.decide(p, adr, anna, True)
    assert e["section"].get("primary_domain") == e["df1"].uuid  # the section goes back all the same
    assert p.model.get(domain.uuid) is not None  # the domain stays: a function uses it
    p.close()


def test_a_function_moved_goes_back(tmp_path):
    p, e = project(tmp_path)
    function = p.new_element("system_function", id="SF-DF01-01", name="Localizzare", domain=e["df1"].uuid)
    adr = p.new_element("adr", id="ADR-070", title="Spostamento", adr_type=ADR_FUNCTION, status="Proposta",
                        function=function.uuid, to_domain=e["df4"].uuid)
    assert adr.get("function_from") == e["df1"].uuid  # recorded while open
    previous = adr.copy()
    adr.set("status", DECIDED)
    p.update(adr, previous)
    previous = function.copy()  # the team moves the function after the decision
    function.set("domain", e["df4"].uuid)
    p.update(function, previous)
    assert adr.get("function_from") == e["df1"].uuid  # not overwritten: the function is in the domain proposed
    assert revert_preview(p.model, adr) == [(f"{function.get('id')} → DF01 Trackside", True)]
    ro.ask(p, adr, luca, "Meglio dov'era")
    ro.decide(p, adr, anna, True)
    assert function.get("domain") == e["df1"].uuid
    p.close()


def test_types_applied_by_hand_say_so(tmp_path):
    p, e = project(tmp_path)
    adr = p.new_element("adr", id="ADR-080", title="Fusione", adr_type=ADR_MERGE_DOMAINS, status=DECIDED)
    notes = revert_notes(p.model, adr)
    assert notes and "a mano" in notes[0] and "separati" in notes[0]
    p.close()


def test_a_request_on_a_team_branch_reaches_main(tmp_path):
    """The team asks on its branch, the DA accepts on main after the integration: both travel without conflicts."""
    from arcadia_tool.storage.merge import merge_files, merged_model

    p, e = project(tmp_path)
    adr = decided_reallocation(p, e)
    base = _files(p)
    request = ro.ask(p, adr, mario, "Da rivedere")
    p.save()
    team = _files(p)
    result = merge_files(base, base, team)
    assert not result.conflicts
    merged = merged_model(result.files)
    assert [m.uuid for m in ro.pending(merged, merged.get(adr.uuid))] == [request.uuid]
    p.close()


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_the_sheet_asks_and_the_da_accepts(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QMessageBox, QPushButton

    from arcadia_tool.model.teams import edit_denied
    from arcadia_tool.ui import feedback as ui
    from arcadia_tool.ui.element_editor import ElementEditor

    p, e = project(tmp_path)
    adr = decided_reallocation(p, e)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: QMessageBox.Ok)

    def sheet(user, da):
        editor = ElementEditor()
        editor.approver = (lambda: user.full_name) if da else (lambda: None)
        editor.user_of = lambda: user
        editor.edit_denied = lambda kind, field=None: edit_denied(p.model, user, kind, field)
        editor.edit(p, adr)
        return editor, {b.text() for b in editor.findChildren(QPushButton)}

    # A member of a team: «Richiedi riapertura…», the window says what would go back.
    editor, shown = sheet(mario, False)
    assert "Richiedi riapertura…" in shown and not any(t.startswith("Valuta riapertura") for t in shown)
    window = ui.ReopenRequestDialog(p.model, adr)
    assert not window.buttons.button(QDialogButtonBox.Ok).isEnabled()
    window.text.setPlainText("Non eravamo d'accordo")
    assert window.buttons.button(QDialogButtonBox.Ok).isEnabled() and window.reason() == "Non eravamo d'accordo"

    class Asked:
        def __init__(self, *a, **k):
            pass

        def exec(self):
            return QDialog.Accepted

        def reason(self):
            return "Non eravamo d'accordo"
    monkeypatch.setattr(ui, "ReopenRequestDialog", Asked)
    editor.ask_reopening()
    [request] = ro.pending(p.model, adr)
    assert not p.is_modified  # saved at once
    _editor, shown = sheet(mario, False)
    assert "Richiedi riapertura…" not in shown  # once, until the DA answers
    # The DA: «Valuta riapertura (1)…»; the window lists the request, rejecting needs why.
    editor, shown = sheet(anna, True)
    assert "Valuta riapertura (1)…" in shown and "Annulla approvazione…" in shown
    window = ui.ReopenDecisionDialog(p.model, adr, [request])
    assert not window.reject_button.isEnabled()
    window.text.setPlainText("Va rivista")
    assert window.reject_button.isEnabled()

    class Accepted:
        accepted_reopening = True

        def __init__(self, *a, **k):
            pass

        def exec(self):
            return QDialog.Accepted

        def note(self):
            return "Rivediamola"
    monkeypatch.setattr(ui, "ReopenDecisionDialog", Accepted)
    editor.decide_reopening()
    assert adr.get("status") == IN_REVIEW and e["clause"].get("primary_domain") != e["df4"].uuid
    card = "\n".join(label.text() for label in editor.findChildren(QLabel))
    assert "Richiesta di riapertura" in card and "accettata" in card
    p.close()


def test_the_outcome_written_by_earlier_versions_becomes_the_status(tmp_path):
    from arcadia_tool.model.adr import has_da_notes, outcome
    from arcadia_tool.storage.project import Project

    p, e = project(tmp_path)
    cases = {"Respinta": ("Revisionato DA", "Respinta"), "Accolta": ("Revisionato DA", "Decisa"),
             "Accolta con modifiche": ("Decisa", "Decisa"), "Commenti DA": ("Proposta", "Proposta")}
    made = {}
    for decision, (status, _after) in cases.items():
        made[decision] = p.new_element("adr", title=decision, adr_type=ADR_MERGE_DOMAINS, status=status,
                                       da_decision=decision, da_notes="Vedi sotto" if decision == "Commenti DA" else None)
    superseded = p.new_element("adr", title="Superata", adr_type=ADR_MERGE_DOMAINS, status="Superata",
                               da_decision="Respinta")
    p.save()
    p.close()
    again = Project.open(p.path)
    for decision, (_status, after) in cases.items():
        adr = again.model.get(made[decision].uuid)
        assert adr.get("status") == after and adr.get("da_decision") is None, decision
    assert outcome(again.model.get(made["Respinta"].uuid)) == "Respinta"
    assert again.model.get(made["Accolta"].uuid).get("decision_date")
    assert has_da_notes(again.model.get(made["Commenti DA"].uuid))
    assert again.model.get(superseded.uuid).get("status") == "Superata"
    again.save()  # saved with the next save: not migrated again
    again.close()
