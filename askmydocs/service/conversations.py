"""Resolve typed references before any indexing, retrieval or model call."""

from dataclasses import dataclass, field
import re
from uuid import uuid4

from askmydocs.service.snapshots import Version

TAG = re.compile(r"(?<![\w@])@v(\d{1,9})(?!\w)", re.IGNORECASE)
MENTION = re.compile(r"\bversions?\s+(?:v\s*)?(\d{1,9})\b", re.IGNORECASE)
LIST = re.compile(r"\bversions\s+((?:v?\d{1,9})(?:\s*(?:,|and|&)\s*v?\d{1,9})+)", re.IGNORECASE)
COMPARISON = re.compile(r"\b(?:compare|differences?|versus|vs)\b|\bwhat (?:has )?changed\b", re.IGNORECASE)
AMBIGUOUS = re.compile(r"(?<![\w@])@v(?!\d|\w)|\b(?:another|previous|older|earlier) version\b", re.IGNORECASE)


@dataclass(frozen=True)
class Scope:
    ids: tuple[str, ...]
    comparison: bool
    reason: str | None = None

    @property
    def minimum(self) -> int:
        return 2 if self.comparison else 1


def references(question: str) -> list[int]:
    mentions = [(m.start(), int(m.group(1))) for pattern in (TAG, MENTION) for m in pattern.finditer(question)]
    for match in LIST.finditer(question):
        for number in re.finditer(r"\d+", match.group(1)):
            mentions.append((match.start(1) + number.start(), int(number.group())))
    return list(dict.fromkeys(number for _, number in sorted(mentions)))


def resolve(question: str, versions: list[Version], default=()) -> Scope:
    numbers = references(question)
    compare = bool(COMPARISON.search(question))
    by_number = {version.number: version.id for version in versions}
    if numbers:
        ids = tuple(by_number[number] for number in numbers if number in by_number)
        missing = [f"v{number}" for number in numbers if number not in by_number]
        if missing:
            return Scope(ids, compare, f"{', '.join(missing)} unavailable. Select the versions to use.")
    else:
        available = set(by_number.values())
        ids = tuple(identifier for identifier in default if identifier in available)
        if len(ids) != len(default):
            return Scope(ids, compare, "A previously selected version is unavailable. Choose the versions to use.")
    if AMBIGUOUS.search(question):
        return Scope(ids, compare, "Confirm which saved versions you mean.")
    if len(ids) < (2 if compare else 1):
        return Scope(ids, compare, "Choose at least two versions to compare." if compare
                     else "Choose a saved version to start this conversation.")
    return Scope(ids, compare)


def confirm(ids, versions: list[Version], *, minimum: int = 1) -> tuple[str, ...]:
    unique = tuple(dict.fromkeys(ids))
    available = {version.id for version in versions}
    if any(identifier not in available for identifier in unique):
        raise ValueError("A selected version is unavailable. Refresh the picker and try again.")
    if len(unique) < minimum:
        raise ValueError(f"Select at least {minimum} version{'s' if minimum != 1 else ''}.")
    return unique


@dataclass
class Pending:
    question: str
    id: str = field(default_factory=lambda: uuid4().hex)


@dataclass
class Conversation:
    id: str = field(default_factory=lambda: str(uuid4()))
    title: str = "New chat"
    revision: int = 0
    named: bool = False
    default: tuple[str, ...] = ()
    turns: list[dict] = field(default_factory=list)
    pending: Pending | None = None
    last_confirmation: tuple[str, dict] | None = None

    @classmethod
    def from_row(cls, row):
        state = row["state"]
        pending = state.get("pending")
        return cls(id=row["id"], title=row["title"], revision=row["revision"],
                   named=state.get("named", False),
                   default=tuple(state.get("default", ())), turns=state.get("turns", []),
                   pending=Pending(**pending) if pending else None,
                   last_confirmation=state.get("last_confirmation"))

    def label(self):
        return {"id": self.id, "title": self.title, "named": self.named}

    def name_from(self, question):
        if not self.named and self.title == "New chat":
            self.title = (" ".join(TAG.sub("", question).split()) or question)[:80]
            self.named = True

    def state(self):
        return {"default": self.default, "turns": self.turns, "named": self.named,
                "pending": vars(self.pending) if self.pending else None,
                "last_confirmation": self.last_confirmation}

    def record(self, turn: dict, scope: tuple[str, ...]):
        if not self.default:
            self.default = scope
        self.turns.append(turn)
        self.turns = self.turns[-30:]
        self.pending = None

    def summary(self):
        return {**self.label(), "default": self.default, "turns": self.turns}
