"""Viva policy (deterministic): definition → application → transfer for each concept. A right answer moves up a level; a
miss gets one short follow-up; a second miss closes that concept. Scoring reads only the words of the confirmed answer,
so accent, speed and pauses never count. Low-confidence transcripts are confirmed by the learner before scoring."""
import re
import unicodedata

POLICY = "viva-v1"
LEVELS = ("definition", "application", "transfer")
CONFIRM_BELOW = 0.6
MAX_TURNS = 10


def normalise(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).casefold()
    t = re.sub(r"[^\w\s.%-]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def score(answer: str, accept_any: list[list[str]]) -> bool | None:
    """Every keyword group must be hit by one of its words. None when the question has no automatic key."""
    if not accept_any:
        return None
    t = f" {normalise(answer)} "
    return all(any(re.search(rf"(?<![\w.]){re.escape(normalise(w))}(?![\w])", t) for w in group) for group in accept_any)


def start(nodes: list[str], bank: dict[str, dict[str, str]], max_turns: int = MAX_TURNS) -> dict:
    """bank: {node: {level: item_id}}. Concepts without a definition question are skipped. A module viva passes a larger
    max_turns so every concept in it gets asked."""
    queue = [n for n in nodes if bank.get(n, {}).get("definition")]
    return {"policy": POLICY, "queue": queue, "bank": bank, "node": None, "level": None, "follow_up_used": False, "done": [], "turns": 0,
            "outcome": {}, "max_turns": max_turns}


def first(st: dict) -> dict:
    return _next_node(st)


def _next_node(st: dict) -> dict:
    remaining = [n for n in st["queue"] if n not in st["done"]]
    if not remaining or st["turns"] >= st.get("max_turns", MAX_TURNS):
        st["node"], st["level"] = None, None
        return st
    st["node"], st["level"], st["follow_up_used"] = remaining[0], "definition", False
    return st


def advance(st: dict, correct: bool | None) -> tuple[dict, str]:
    """Returns (state, next prompt kind: question|follow_up|end). Unscorable answers are treated like a miss."""
    st["turns"] += 1
    node, level = st["node"], st["level"]
    out = st["outcome"].setdefault(node, {"reached": level, "levels": {}})
    if correct:
        out["levels"][level] = True
        nxt = LEVELS.index(level) + 1
        if nxt < len(LEVELS) and st["bank"][node].get(LEVELS[nxt]) and st["turns"] < st.get("max_turns", MAX_TURNS):
            st["level"], st["follow_up_used"] = LEVELS[nxt], False
            out["reached"] = LEVELS[nxt]
            return st, "question"
        st["done"].append(node)
    elif not st["follow_up_used"] and st["turns"] < st.get("max_turns", MAX_TURNS):
        st["follow_up_used"] = True
        return st, "follow_up"
    else:
        out["levels"][level] = False
        st["done"].append(node)
    _next_node(st)
    return st, "question" if st["node"] else "end"


def summary(outcome: dict) -> dict:
    """Highest level shown per concept, for feedback and faculty review."""
    res = {}
    for node, o in outcome.items():
        shown = [lv for lv in LEVELS if o["levels"].get(lv)]
        res[node] = {"highest": shown[-1] if shown else None, "levels": o["levels"]}
    return res


if __name__ == "__main__":
    acc = [["left", "first"], ["unmatched", "no match", "without"]]
    assert score("A LEFT join keeps rows WITHOUT a match", acc) is True
    assert score("left join keeps everything", acc) is False
    assert score("ఎడమ పట్టిక left rows unmatched", acc) is True
    assert score("it is 25 percent", [["25"]]) and not score("it is 125", [["25"]]) and not score("2.5", [["25"]])
    b = {"N": {"definition": "d", "application": "a", "transfer": "t"}, "M": {"definition": "d2"}}
    s = first(start(["N", "M", "X"], b))
    assert (s["node"], s["level"]) == ("N", "definition")
    s, k = advance(s, True)
    assert (k, s["level"]) == ("question", "application")  # a right definition leads to an application question
    m = first(start(["N", "M"], b, max_turns=2))
    m, _ = advance(m, True)
    m, k2 = advance(m, True)
    assert k2 == "end" and m["max_turns"] == 2  # the per-session cap ends the viva
    s, k = advance(s, False)
    assert k == "follow_up"
    s, k = advance(s, False)
    assert (k, s["node"], s["level"]) == ("question", "M", "definition")
    s, k = advance(s, True)
    assert k == "end" and summary(s["outcome"])["N"]["highest"] == "definition"
    print("viva policy ok")
