"""The tags in the texts of the ADR: «@[FBK]», «@[Mario Rossi]», «@[Design Authority]». The Design Authority tags
teams and members in its observations on an ADR (Osservazioni DA); everyone tags the DA, the teams and their members
in the messages of the discussions. A tag is written in the text itself, as the window to choose it inserts it: it
travels with the text (Pubblica, Invia, Ricevi, the integration of the branches) and is read by every version.

Who is tagged gets a notification (see model.notifications): a team tagged, each of its members; the DA tagged, each
of its members. The tag is recognized by the ID or the name of the team, by the name of the member (case, accents
and the order of the words do not matter)."""
import re
from dataclasses import dataclass

from arcadia_tool.model.teams import design_authority, member_of, member_rows, memberships, person_key

# The brackets may come escaped («@\\[FBK\\]») from a text with styles saved as Markdown.
TAG = re.compile(r"@\\?\[([^\[\]\n]{1,80}?)\\?\]")
DA_LABEL = "Design Authority"


@dataclass(frozen=True)
class Candidate:
    label: str  # what is written between the brackets
    kind: str  # "da", "team", "member"
    detail: str  # shown next to it in the list (the team of a member, the name of a team)
    team: str = ""  # the uuid of the team (of the member)


def tag(label):
    return f"@[{label}]"


def text_fields(element):
    """The texts of an ADR that can tag (the observations of the DA, the reasons…): [(field, label, text)], those
    of its type with a tag."""
    from arcadia_tool.model.schema import TEXT
    return [(f.name, f.label_for(element), element.get(f.name)) for f in element.schema.fields
            if f.type == TEXT and f.stored and f.applies(element) and TAG.search(element.get(f.name) or "")]


def candidates(model):
    """Whom a text can tag: the Design Authority, the teams, their members."""
    result = []
    da = design_authority(model)
    if da is not None:
        result.append(Candidate(DA_LABEL, "da", " · ".join(str(v) for v in (da.get("id"), da.get("name")) if v),
                                da.uuid))
    for team in sorted(model.of_kind("team"), key=lambda t: (t.get("id") or t.get("name") or "").casefold()):
        label = team.get("id") or team.get("name")
        if label:
            result.append(Candidate(label, "team", team.get("name") if team.get("id") else "Team", team.uuid))
    seen = set()
    for team in model.of_kind("team"):
        for row in member_rows(team):
            name = (row.get("name") or "").strip()
            if name and (person_key(name), team.uuid) not in seen:
                seen.add((person_key(name), team.uuid))
                result.append(Candidate(name, "member", team.get("id") or team.get("name") or "", team.uuid))
    return result


def labels(text):
    return [m.group(1).replace("\\", "").strip() for m in TAG.finditer(text or "")]


def emphasized(text):
    """The text with its tags in bold (Markdown), to show it."""
    return TAG.sub(lambda m: f"**@{m.group(1).replace(chr(92), '').strip()}**", text or "")


def resolve(model, label):
    """What a tag names: [("team", team)] for a team or the DA, [("member", team, name)] for a member (in each team
    they belong to); [] if nothing."""
    key = person_key(label)
    if not key:
        return []
    da = design_authority(model)
    if label.strip().casefold() in (DA_LABEL.casefold(), "da") and da is not None:
        return [("team", da)]
    teams = [t for t in model.of_kind("team") if key in (person_key(t.get("id")), person_key(t.get("name")))]
    if teams:
        return [("team", t) for t in teams]
    return [("member", t, r.get("name")) for t in model.of_kind("team") for r in member_rows(t)
            if person_key(r.get("name")) == key]


def tags_user(model, text, user):
    """How the text tags the user: "personal" (by name), "team" (a team of theirs, or the DA if they belong to it),
    or None."""
    if user is None or not text or not TAG.search(text):
        return None
    mine = {t.uuid for t, _row in memberships(model, user)}
    found = None
    for label in labels(text):
        for target in resolve(model, label):
            if target[0] == "member" and member_of(target[1], user) is not None and \
                    person_key(member_of(target[1], user).get("name")) == person_key(target[2]):
                return "personal"
            if target[0] == "team" and target[1].uuid in mine:
                found = "team"
    return found


def tagged_names(model, text):
    """The labels of the tags of a text that name someone in the project (for the tooltips, the checks)."""
    return [label for label in labels(text) if resolve(model, label)]
