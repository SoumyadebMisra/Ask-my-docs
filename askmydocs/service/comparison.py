"""Compare immutable source files directly. Retrieval is for explaining the diff."""

from difflib import SequenceMatcher
import re

from askmydocs.service.rag import citation


def classified(before: dict[str, str], after: dict[str, str]):
    for path in sorted(before.keys() | after.keys()):
        if path not in before:
            yield path, "added"
        elif path not in after:
            yield path, "removed"
        elif before[path] != after[path]:
            yield path, "modified"


def line_list(text: str) -> list[str]:
    return re.split(r"\r\n|\r|\n", text) if text else []


def file_changes(before, after, earlier=None, later=None, preferred=()):
    changes = []
    preview_budget = 12_000
    preferred = set(preferred)
    ordered = sorted(classified(before, after), key=lambda entry: (entry[0] not in preferred, entry[0]))
    for path, kind in ordered:
        old, new = line_list(before.get(path, "")), line_list(after.get(path, ""))
        change = {"path": path, "kind": kind, "hunks": [], "truncated": False}
        changes.append(change)
        # Keep exact file status even when a pathological source is too large for a line preview.
        if len(old) + len(new) > 20_000 or preview_budget <= 0:
            change["truncated"] = True
            continue
        for op, a, b, c, d in SequenceMatcher(None, old, new).get_opcodes():
            if op == "equal":
                continue
            if len(change["hunks"]) == 8 or preview_budget <= 0:
                change["truncated"] = True
                break
            old_text = "\n".join(old[a:b])
            new_text = "\n".join(new[c:d])
            old_excerpt = old_text[:min(1_600, preview_budget)]
            preview_budget -= len(old_excerpt) + 100
            new_excerpt = new_text[:min(1_600, max(0, preview_budget))]
            preview_budget -= len(new_excerpt) + 100
            if len(old_text) > len(old_excerpt) or len(new_text) > len(new_excerpt):
                change["truncated"] = True
            old_cite = citation(earlier, path, old_excerpt, a + 1, b, token=f"lines-{a+1}-{b}") if earlier and a != b else None
            new_cite = citation(later, path, new_excerpt, c + 1, d, token=f"lines-{c+1}-{d}") if later and c != d else None
            change["hunks"].append({"before": old_excerpt, "after": new_excerpt,
                                    "earlier": old_cite, "later": new_cite})
    return changes


def compare_snapshots(snapshots, preferred=()):
    ordered = sorted(snapshots, key=lambda pair: pair[0].number)
    return [
        {"before": earlier.label, "after": later.label,
         "files": file_changes(before, after, earlier, later, preferred)}
        for (earlier, before), (later, after) in zip(ordered, ordered[1:])
    ]


def model_diff(comparisons):
    return [
        {"before": pair["before"], "after": pair["after"], "paths": [
            {"path": file["path"], "kind": file["kind"], "changes": [
                {"before": hunk["before"][:400], "after": hunk["after"][:400]}
                for hunk in file["hunks"][:2]
            ]} for file in pair["files"][:4]
        ]} for pair in comparisons[:3]
    ]


def changed_evidence(comparisons, maximum=12):
    unique = {}
    for pair in comparisons:
        for file in pair["files"]:
            for hunk in file["hunks"]:
                for item in (hunk["earlier"], hunk["later"]):
                    if item:
                        unique.setdefault(item["id"], item)
                        if len(unique) >= maximum:
                            return list(unique.values())
    return list(unique.values())
