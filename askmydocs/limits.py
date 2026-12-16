"""Rate rules shared by process-local and Postgres counters."""

from dataclasses import asdict, dataclass
from threading import Lock
import time

from askmydocs.auth import require_member
from askmydocs.generation import setting


@dataclass(frozen=True)
class Rate:
    scope: str
    duration: int
    maximum: int


class LimitReached(Exception):
    def __init__(self, seconds: int):
        self.seconds = seconds
        minutes = (seconds + 59) // 60
        super().__init__(
            f"Rate limit reached. Try again in {seconds}s." if seconds <= 60
            else f"Rate limit reached. Try again in about {minutes} minutes."
        )


def limits_for(actor, operation: str) -> list[Rate]:
    role = "member" if actor.member else "guest"
    defaults = {
        ("guest", "ask"): (5, 20),
        ("member", "ask"): (15, 100),
        ("member", "draft"): (3, 20),
        ("guest", "index"): (2, 10),
        ("member", "index"): (4, 20),
    }
    if operation == "draft":
        require_member(actor)
    minute, day = defaults[role, operation]
    key = f"{role}:{actor.key}:{operation}"

    def maximum(name, default):
        try:
            return max(1, int(setting(f"ASK_DOCS_RATE_{name}", str(default))))
        except ValueError:
            return default

    rates = [
        Rate(key, 60, maximum(f"{role}_{operation}_MINUTE".upper(), minute)),
        Rate(key, 86_400, maximum(f"{role}_{operation}_DAY".upper(), day)),
    ]
    if not actor.member:
        global_cap = 300 if operation == "ask" else 80
        rates.append(Rate(f"all_guests:{operation}", 86_400,
                          maximum(f"GUEST_GLOBAL_{operation}_DAY".upper(), global_cap)))
    return rates


class ProcessCounters:
    def __init__(self):
        self._lock = Lock()
        self._hits: dict[tuple[str, int, int], int] = {}

    def take(self, rates: list[Rate], *, now: int | None = None) -> int:
        with self._lock:
            epoch = int(time.time()) if now is None else now
            self._hits = {
                key: count for key, count in self._hits.items() if key[2] + key[1] > epoch
            }
            windows = [
                ((rate.scope, rate.duration, epoch - epoch % rate.duration), rate.maximum)
                for rate in rates
            ]
            retry = max((key[2] + key[1] - epoch for key, maximum in windows
                         if self._hits.get(key, 0) >= maximum), default=0)
            if retry:
                return retry
            for key, _ in windows:
                self._hits[key] = self._hits.get(key, 0) + 1
            return 0


local_counters = ProcessCounters()


def consume(actor, operation: str, store=None) -> None:
    rates = limits_for(actor, operation)
    retry = store.take_rate([asdict(rate) for rate in rates]) if store else local_counters.take(rates)
    if retry:
        raise LimitReached(retry)
