"""The feedback the Design Authority asks some teams for, before deciding on an ADR («Richiesta feedback»).

The DA sets the status «Richiesta feedback» and chooses whom to ask: one or more teams, each whole or only some of
its members (by default the teams that receive what the ADR proposes). It may ask again later, to the same or to
others («Richiedi nuovo feedback…»): every request is kept in the ADR (feedback_requests, feedback_recipients), the
newest last, and only the newest waits for answers.

The teams answer in the discussion of the ADR, with a message that has an opinion (stance: Favorevole, Contrario,
Osservazioni) and names the request it answers. A message is an element of its own: the answers written on the
branches of different teams are all kept when the branches are integrated into the main one, without conflicts.

A team asked as a whole has answered when one of its members has; a team asked through some of its members, when
each of them has. Nothing is written in the model to notify: the notifications are worked out from the ADR and the
messages (see model.notifications), on the branch where they are."""
import uuid as uuidlib
from dataclasses import dataclass, field
from datetime import date

from arcadia_tool.model.adr import DECIDED, FEEDBACK, OPEN
from arcadia_tool.model.teams import (design_authority, member_of, member_rows, memberships, person_key)

STANCES = ("Favorevole", "Contrario", "Osservazioni")
STANCE_COLORS = {"Favorevole": ("#166534", "#DCFCE7"), "Contrario": ("#B42318", "#FEE4E2"),
                 "Osservazioni": ("#92400E", "#FEF3C7")}


def requests(adr):
    """The requests of feedback of the ADR, the oldest first: rows {request, date, by, note}."""
    return [r for r in adr.get("feedback_requests") or [] if isinstance(r, dict) and r.get("request")]


def last_request(adr):
    rows = requests(adr)
    return rows[-1] if rows else None


def recipients(adr, request):
    """The teams asked by a request: [{team, members}] (members: names; none, the whole team)."""
    key = request.get("request") if isinstance(request, dict) else request
    return [{"team": r.get("team"), "members": list(_names(r.get("members")))}
            for r in adr.get("feedback_recipients") or [] if isinstance(r, dict) and r.get("request") == key
            and r.get("team")]


def _names(value):
    if isinstance(value, str):
        return [n.strip() for n in value.split(",") if n.strip()]
    return [n for n in value or [] if n]


def default_recipients(model, adr):
    """The teams to ask by default: those receiving what the ADR proposes (its destinations), the Design Authority
    excepted; [] if the ADR names none."""
    from arcadia_tool.model.notifications import destination_teams

    da = design_authority(model)
    teams = [model.get(t) for t in destination_teams(model, adr, concerns=False)]
    return [{"team": t.uuid, "members": []} for t in teams if t is not None and (da is None or t.uuid != da.uuid)]


def add_request(adr, rows, note="", by="", today=None):
    """A new request of feedback in the ADR (rows: [{team, members}]) and the ADR in «Richiesta feedback». Returns
    the key of the request."""
    key = uuidlib.uuid4().hex[:8]
    adr.set("feedback_requests", [*(adr.get("feedback_requests") or []),
                                  {"request": key, "date": f"{(today or date.today()):%d/%m/%Y}", "by": by or "",
                                   "note": (note or "").strip()}])
    adr.set("feedback_recipients", [*(adr.get("feedback_recipients") or []),
                                    *({"request": key, "team": r["team"], "members": list(r.get("members") or [])}
                                      for r in rows if r.get("team"))])
    adr.set("status", FEEDBACK)
    return key


def needs_request(previous, adr):
    """The ADR is put in «Richiesta feedback» and has no request yet: whom to ask is to choose before saving."""
    return adr.kind == "adr" and adr.get("status") == FEEDBACK and \
        (previous is None or previous.get("status") != FEEDBACK) and not requests(adr)


# --- who answers ------------------------------------------------------------------------------------------------

def _row_name(team, user):
    row = member_of(team, user)
    return row.get("name") if row is not None else None


def asked_as(model, adr, user, request=None):
    """The team through which the user is asked by the request (the newest by default), or None: they are a member
    of a team asked as a whole, or one of the members named."""
    request = request or last_request(adr)
    if request is None or user is None:
        return None
    for row in recipients(adr, request):
        team = model.get(row["team"])
        if team is None:
            continue
        name = _row_name(team, user)
        if name is None:
            continue
        if not row["members"] or person_key(name) in {person_key(n) for n in row["members"]}:
            return team
    return None


def answers(model, adr, request):
    """The messages answering the request, the oldest first."""
    from arcadia_tool.model.discussions import messages_of

    key = request.get("request")
    return [m for m in messages_of(model, adr) if m.get("feedback_request") == key and m.get("stance")
            and not m.get("deleted")]


@dataclass
class Answer:
    who: str  # the member, or the team when asked as a whole
    stance: str = ""  # "" while waiting
    when: str = ""
    message: object = None


@dataclass
class RecipientState:
    team: object
    members: list
    answers: list = field(default_factory=list)  # [Answer]

    @property
    def complete(self):
        return bool(self.answers) and all(a.stance for a in self.answers)


def state(model, adr, request):
    """For each team asked by the request: who answered, how, who is still to answer."""
    replies = answers(model, adr, request)
    result = []
    for row in recipients(adr, request):
        team = model.get(row["team"])
        if team is None:
            continue
        mine = [m for m in replies if m.get("team") == team.uuid or _member_named(team, m.get("author"))]
        if row["members"]:
            items = []
            for name in row["members"]:
                said = [m for m in mine if person_key(m.get("author")) == person_key(name)]
                last = said[-1] if said else None
                items.append(Answer(name, last.get("stance") if last else "", last.get("posted") if last else "",
                                    last))
        else:
            items = [Answer(m.get("author") or "", m.get("stance"), m.get("posted") or "", m) for m in mine] or \
                [Answer(team.get("id") or team.get("name") or "", "")]
        result.append(RecipientState(team, list(row["members"]), items))
    return result


def _member_named(team, name):
    return bool(name) and any(person_key(r.get("name")) == person_key(name) for r in member_rows(team))


def waiting_for(model, adr, user):
    """The newest request of an ADR still open is waiting for the user's answer: they are asked by it (see asked_as)
    and neither they nor (for a team asked as a whole) their team have answered. The request, or None."""
    if adr.get("status") not in OPEN or adr.get("status") == DECIDED:
        return None
    request = last_request(adr)
    team = asked_as(model, adr, user, request)
    if team is None:
        return None
    for recipient in state(model, adr, request):
        if recipient.team.uuid != team.uuid:
            continue
        name = _row_name(team, user)
        if recipient.members:
            mine = [a for a in recipient.answers if person_key(a.who) == person_key(name)]
            if mine and all(a.stance for a in mine):
                return None
        elif any(a.stance for a in recipient.answers):
            return None
    return request


def may_answer(model, adr, user):
    """The user may give their opinion: asked by the newest request of an ADR still open."""
    return adr.get("status") in OPEN and asked_as(model, adr, user) is not None


def answer(project, adr, user, stance, text, files=()):
    """The opinion of the user on the newest request, as a message of the discussion. Returns the message."""
    from arcadia_tool.model import discussions

    if stance not in STANCES:
        raise ValueError(f"Parere non valido: {stance}")
    request = last_request(adr)
    team = asked_as(project.model, adr, user, request)
    if team is None:
        raise ValueError("Non sei tra i destinatari della richiesta di feedback.")
    message = discussions.post(project, adr, user, text, team=team, files=files)
    previous = message.copy()
    message.set("stance", stance)
    message.set("feedback_request", request.get("request"))
    project.update(message, previous)
    return message


def team_label(team):
    return " · ".join(str(v) for v in (team.get("id"), team.get("name")) if v) if team is not None else "?"


def members_of(model, team_uuid):
    """The names of the members of a team, to choose whom to ask."""
    team = model.get(team_uuid) if team_uuid else None
    return [r.get("name") for r in member_rows(team) if r.get("name")] if team is not None else []


def user_teams(model, user):
    return [t for t, _row in memberships(model, user)]
