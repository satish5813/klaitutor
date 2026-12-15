"""The notes show one Easy and one Hard solved question; those two never appear in practice, checks, the exam or revision."""
from types import SimpleNamespace as N

from app import gaps
from app.coursepage import clause


def _item(ext, diff, type_="mcq", mode="practice"):
    return N(id=ext, external_id=ext, difficulty=diff, type=type_, mode=mode, status="approved")


def test_examples_only_when_enough_stay_for_practice():
    easy = [_item(f"E{i}", 1) for i in range(4)]
    hard = [_item(f"H{i}", 5) for i in range(2)]
    ex = gaps.worked_examples(easy + hard + [_item("C1", 5, type_="case")])
    assert ex["easy"].external_id == "E3"  # fixed rule: last by id
    assert "hard" not in ex  # two Hard MCQs are too few to give one away
    assert "easy" not in gaps.worked_examples(easy[:3])
    assert gaps.worked_examples(easy + hard + [_item("H2", 4)])["hard"].external_id == "H2"


def test_mind_map_points_end_on_whole_clauses():
    cut = "An anti-join (approved customers) inside a CTE pipeline finds them; each"  # stored with "…" by an older build
    assert clause(cut, len(cut) - 1) == "An anti-join (approved customers) inside a CTE pipeline finds them"
    assert clause("Short point.", 60) == "Short point."
