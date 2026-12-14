"""Read-only line comparisons. No proposal is executed or graded here."""
from difflib import SequenceMatcher


def winning_changes(doc):
    idx = doc.get("winner")
    if idx is None:
        return None
    winner = doc["attempts"][idx]
    if not winner.get("passed") or not winner.get("code") or not doc.get("reference"):
        return None
    original = doc["reference"].splitlines()
    rewrite = winner["code"].splitlines()
    spans = SequenceMatcher(None, original, rewrite).get_opcodes()
    return {
        "spans": [list(span) for span in spans],
        "removed": sum(b - a for kind, a, b, _, _ in spans if kind != "equal"),
        "added": sum(d - c for kind, _, _, c, d in spans if kind != "equal"),
    }

