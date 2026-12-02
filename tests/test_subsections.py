"""The sub-sections of the SRS: headings of four numbers or more over their clauses («Titolo», e.g. 3.4.2.2 «Balise
groups composed of two or more balises»). They are chosen, shown and reallocated as the sections (three numbers);
the section containing them stays the unit of the work of the domains (A4-01, one ADR of reallocation per section)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from arcadia_tool.checks import run
from arcadia_tool.model.adr import (approve_reallocation, principal_of, realloc_scope, reallocation_problems,
                                    same_section, scope_mismatch, scope_of_item, section_of)
from arcadia_tool.model.coverage import derivable
from arcadia_tool.model.schema import ADR_SECTION, SCOPE_CLAUSES, SCOPE_SECTION
from arcadia_tool.storage.project import Project


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def build(tmp_path):
    p = Project.create(tmp_path / "p", "Prova")
    one, two = p.new_element("domain", name="Uno"), p.new_element("domain", name="Due")
    n = iter(range(1, 100))

    def req(ident, item_type, parent=None, **values):
        return p.new_element("requirement", id=ident, item_type=item_type, sequence=next(n),
                             parent=parent.uuid if parent else None, **values)

    chapter = req("3.4", "Capitolo", title="Balise configuration and linking")
    section = req("3.4.2", "Sezione", chapter, title="Balise Co-ordinate System", primary_domain=one.uuid)
    direct = req("3.4.2.1", "Requisito", section, text="Every balise group has its own co-ordinate system.")
    sub = req("3.4.2.2", "Titolo", section, title="Balise groups composed of two or more balises")
    first = req("3.4.2.2.1", "Requisito", sub, text="The origin of the co-ordinate system…")
    second = req("3.4.2.2.2", "Requisito", sub, text="The nominal direction…")
    other_sub = req("3.4.2.3", "Titolo", section, title="Balise groups composed of a single balise")
    single = req("3.4.2.3.1", "Requisito", other_sub, text="Balise groups consisting of only one single balise…")
    return p, dict(one=one, two=two, chapter=chapter, section=section, direct=direct, sub=sub, first=first,
                   second=second, other_sub=other_sub, single=single)


def realloc(p, items, primary, scope=None):
    return p.new_element("adr", title="Spostamento", adr_type=ADR_SECTION, status="Proposta",
                         realloc_item=[i.uuid for i in items], primary_proposed=primary.uuid, realloc_scope=scope)


def test_a_sub_section_is_reallocated_as_a_whole_section(tmp_path):
    p, e = build(tmp_path)
    model = p.model
    assert scope_of_item(e["sub"]) == SCOPE_SECTION and scope_of_item(e["first"]) == SCOPE_CLAUSES
    # Of an earlier version (no «Oggetto» written): read from the items, the sub-section is a section.
    old = realloc(p, [e["sub"]], e["two"])
    assert realloc_scope(model, old) == SCOPE_SECTION
    whole = realloc(p, [e["sub"], e["first"]], e["two"], SCOPE_SECTION)  # its own clause follows it
    assert scope_mismatch(model, whole) == []
    assert scope_mismatch(model, realloc(p, [e["sub"], e["single"]], e["two"], SCOPE_SECTION)) == [e["single"]]
    clauses = realloc(p, [e["sub"]], e["two"], SCOPE_CLAUSES)
    assert scope_mismatch(model, clauses) == [e["sub"]]
    assert any("è una sezione" in t for t in reallocation_problems(model, clauses))
    # A section (three numbers) with a clause of one of its sub-sections: the clause follows the section.
    assert scope_mismatch(model, realloc(p, [e["section"], e["first"]], e["two"], SCOPE_SECTION)) == []

    approve_reallocation(p, whole)
    assert e["sub"].get("primary_domain") == e["two"].uuid
    assert principal_of(model, e["second"]) == e["two"].uuid  # its clauses follow it
    assert principal_of(model, e["single"]) == e["one"].uuid  # the other sub-section stays


def test_the_section_stays_the_unit_of_the_work_of_the_domains(tmp_path):
    p, e = build(tmp_path)
    model = p.model
    assert section_of(model, e["first"]) is e["section"] and section_of(model, e["sub"]) is e["section"]
    assert same_section(model, [e["first"], e["single"], e["direct"]])  # clauses of two sub-sections: one ADR
    # A sub-section with no domain of its own takes that of its section: not a section without domain (A4-01).
    assert not [f for f in run(model, {"A4-01"}) if f.element in (e["sub"].uuid, e["other_sub"].uuid)]
    assert not derivable(e["sub"]) and derivable(e["first"])  # a heading: nothing to derive from it


def test_sub_sections_in_the_windows_with_ticks(app, tmp_path):
    from arcadia_tool.ui.srs_trace import (PARENT, TraceAllocationItemsDialog, TraceClausesDialog,
                                           TraceFunctionDialog, TraceParentDialog, TraceReallocItemsDialog,
                                           TraceSectionsDialog, domain_clauses)

    p, e = build(tmp_path)
    function = p.new_element("system_function", name="Calcola la posizione", domain=e["one"].uuid)
    dialog = TraceFunctionDialog(p, function)
    dialog.sections_only.setChecked(True)  # «Solo sezioni»: the sub-sections too
    shown = {u for u, item in dialog._items.items() if not item.isHidden()}
    assert shown == {e["section"].uuid, e["sub"].uuid, e["other_sub"].uuid}

    whole = realloc(p, [], e["two"], SCOPE_SECTION)
    dialog = TraceReallocItemsDialog(p, whole, "realloc_item")
    assert e["sub"].uuid in dialog.state and e["section"].uuid in dialog.state  # chosen as a section
    assert e["first"].uuid not in dialog.state
    dialog.click(dialog._items[e["sub"].uuid], PARENT)
    assert dialog.selected == [e["sub"].uuid]
    dialog = TraceReallocItemsDialog(p, realloc(p, [], e["two"], SCOPE_CLAUSES), "realloc_item")
    assert e["sub"].uuid not in dialog.state and e["first"].uuid in dialog.state  # only clauses

    new_domain = p.new_element("adr", title="Nuovo", adr_type="Nuovo dominio funzionale")
    field = next(f.name for f in new_domain.schema.fields if f.sections_only and f.applies(new_domain))
    assert e["sub"].uuid in TraceSectionsDialog(p, new_domain, field).state

    request = p.new_element("adr", title="Richiesta", adr_type="Richiesta di allocazione di clausola")
    assert e["sub"].uuid not in TraceAllocationItemsDialog(p, request, "realloc_item").state  # clauses only
    shared = p.new_element("adr", title="Condivisa", adr_type="Condivisione di clausola", shared_items=[e["sub"].uuid])
    clauses = TraceClausesDialog(p, shared, "shared_items")
    assert e["sub"].uuid not in clauses.state and clauses.selected == [e["sub"].uuid]  # kept, not offered
    assert e["sub"].uuid not in TraceParentDialog(p, None).state  # not derivable

    assert e["sub"] not in domain_clauses(model := p.model, e["one"])  # «Tutte le clausole»: not the headings
    assert e["first"] in domain_clauses(model, e["one"])


def test_sub_section_row_in_the_srs_catalogue(app, tmp_path):
    from arcadia_tool.ui.srs_reader import QUICK_ACTIONS, SrsReader, row_kind

    p, e = build(tmp_path)
    assert row_kind(e["sub"]) == "section" and row_kind(e["section"]) == "section"
    assert row_kind(e["first"]) == "clause"
    assert QUICK_ACTIONS["section"][0][0] == "domains"  # «Alloca ai domini funzionali…»
    reader = SrsReader(p)
    badges = reader._domain_badges(e["sub"])  # the domain of its section, grey
    assert [(b[0].split(" ")[0], b[1]) for b in badges] == [(e["one"].label.split(" ")[0], "inherited")]
    assert "3.4.2" in badges[0][2]
    assert reader._domain_badges(e["section"])[0][1] is True
    assert "(dalla sezione)" in reader._links_text(e["sub"])
