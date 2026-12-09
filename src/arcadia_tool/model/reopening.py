"""The reopening of a decided ADR asked by a team (the Design Authority too): to put a decision back into discussion.

A member of a team asks it from the sheet of the ADR («Richiedi riapertura…»), saying why: the request is a message of
the discussion of the ADR (reopen: «Richiesta»), written even if the discussion is closed. A message is an element of
its own: the requests written on the branches of different teams all arrive when the branches are integrated into the
main one, without conflicts.

The Design Authority answers («Valuta riapertura…»), on any branch:
  - accepting: the ADR goes back to «In revisione DA» and what its decision applied to the model is put back, by its
    type (see model.adr.revert_decision; e.g. a clause moved goes back to the domain it was moved from); the
    reopening is recorded among the approvals cancelled, with the request;
  - rejecting, saying why: the decision stays.
Its answer is a message too (reopen: «Accettata» or «Respinta»), in reply to the requests it answers.

Nothing else is written in the model to notify: the DA sees the requests waiting among the notifications, the teams
the answer (see model.notifications)."""
from arcadia_tool.model.adr import CLOSED_DECISIONS, IN_REVIEW, record_revert
from arcadia_tool.model.teams import is_da_member, memberships

ASKED, ACCEPTED, REJECTED = "Richiesta", "Accettata", "Respinta"
COLORS = {ASKED: ("#B45309", "#FEF3C7"), ACCEPTED: ("#166534", "#DCFCE7"), REJECTED: ("#B42318", "#FEE4E2")}
LABELS = {ASKED: "Richiesta di riapertura", ACCEPTED: "Riapertura accettata", REJECTED: "Riapertura respinta"}


def reopenable(adr):
    """A decided ADR (approved or rejected), not superseded: its decision can be put back into discussion."""
    return adr is not None and adr.kind == "adr" and adr.get("status") in CLOSED_DECISIONS


def _messages(model, adr):
    from arcadia_tool.model.discussions import messages_of

    return [m for m in messages_of(model, adr) if m.get("reopen") and not m.get("deleted")]


def requests(model, adr):
    """The requests of reopening of the ADR, the oldest first."""
    return [m for m in _messages(model, adr) if m.get("reopen") == ASKED]


def answer_of(model, adr, request):
    """The answer of the DA to a request (a message «Accettata» or «Respinta» in reply to it), or None."""
    found = [m for m in _messages(model, adr) if m.get("reopen") in (ACCEPTED, REJECTED)
             and m.get("reply_to") == request.uuid]
    return found[-1] if found else None


def pending(model, adr):
    """The requests still waiting for the DA: not answered, while the ADR is decided (reopened meanwhile, e.g. by
    «Annulla approvazione…», they no longer wait)."""
    if not reopenable(adr):
        return []
    return [r for r in requests(model, adr) if answer_of(model, adr, r) is None]


def request_denied(model, adr, user):
    """Why the user may not ask to reopen the ADR, or None."""
    if not reopenable(adr):
        return "Si può chiedere la riapertura solo di un'ADR decisa."
    if user is None or not memberships(model, user):
        return "Chiedono la riapertura i membri dei team del progetto."
    from arcadia_tool.model.discussions import is_author
    if any(is_author(r, user) for r in pending(model, adr)):
        return "Hai già chiesto la riapertura di questa ADR: la Design Authority deve ancora rispondere."
    return None


def ask(project, adr, user, reason, team=None):
    """The request of the user to reopen the ADR, with why: a message of its discussion. Returns the message."""
    from arcadia_tool.model import discussions

    denied = request_denied(project.model, adr, user)
    if denied:
        raise ValueError(denied)
    if not (reason or "").strip():
        raise ValueError("Scrivi perché la decisione va rimessa in discussione.")
    message = discussions.post(project, adr, user, reason, team=team)
    previous = message.copy()
    message.set("reopen", ASKED)
    project.update(message, previous)
    return message


def decide(project, adr, user, accept, note=""):
    """The DA answers the requests waiting: accepting, the ADR reopened (what its decision applied put back, see
    model.adr.revert_decision) and the reopening recorded; rejecting, why (required). The answers are messages in
    reply to each request. Returns (messages written, elements changed with the ADR)."""
    from arcadia_tool.model import discussions

    if not is_da_member(project.model, user):
        raise ValueError("Solo la Design Authority risponde alle richieste di riapertura.")
    waiting = pending(project.model, adr)
    if not waiting:
        raise ValueError("Nessuna richiesta di riapertura in attesa.")
    note = (note or "").strip()
    if not accept and not note:
        raise ValueError("Scrivi perché la riapertura è respinta.")
    da_team = _da_team(project.model, user)
    written, changed = [], []
    for request in waiting:
        text = note or "La Design Authority accetta la riapertura: l'ADR torna in revisione."
        message = discussions.post(project, adr, user, text, team=da_team, reply_to=request)
        previous = message.copy()
        message.set("reopen", ACCEPTED if accept else REJECTED)
        project.update(message, previous)
        written.append(message)
    if accept:
        who = "; ".join(f"{r.get('author') or 'un membro'}"
                        + (f" ({project.model.label(project.model.get(r.get('team')))})"
                           if r.get("team") and project.model.get(r.get("team")) is not None else "")
                        + f": {r.get('text') or ''}" for r in waiting)
        previous = adr.copy()
        record_revert(adr, getattr(user, "full_name", "") or "",
                      f"Riapertura richiesta da {who}" + (f" — {note}" if note else ""),
                      decision=adr.get("status"))
        adr.set("status", IN_REVIEW)
        changed = project.update(adr, previous) or []
    return written, changed


def _da_team(model, user):
    from arcadia_tool.model.teams import design_authority

    da = design_authority(model)
    teams = [t for t, _row in memberships(model, user)] if user is not None else []
    return da if da is not None and any(t.uuid == da.uuid for t in teams) else (teams[0] if teams else None)
