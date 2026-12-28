"""The formula explainer: code reads the formula and the notes' substitution and does every sum; the checks catch the SLM's word slips."""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("formula_video", Path(__file__).parents[1] / "scripts/explainer/formula_video.py")
fv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fv)

FX = ("P(A | B)", "P(B | A) × P(A)", "P(B)")
PARTS = ["P(A | B)", "P(B | A)", "P(A)", "P(B)"]
SOL = fv.solve(FX, "P(success | positive) = 0.8×0.6 / (0.8×0.6 + 0.3×0.4)")
GOOD = {"hook": "Is the product likely to succeed after a positive test?", "answer": "It is 0.80.", "a": "success", "b": "positive test",
        "meanings": ["chance of success given a positive test", "chance of a positive test given success", "chance of success overall",
                     "chance of a positive test overall"], "recap": ["Bayes updates a prior with evidence."]}


def test_formula_is_read_from_the_notes_latex():
    assert fv.formula(r"Bayes: \(P(A\mid B) = \frac{P(B\mid A)\,P(A)}{P(B)}\).") == FX
    assert fv.formula(r"No fraction here: \(E[X] = \sum p_i x_i\).") is None


def test_code_does_the_sums_from_the_notes_substitution():
    assert (SOL["a"], SOL["b"]) == ("success", "positive")
    assert SOL["values"] == {"P(B | A)": "0.8", "P(A)": "0.6", "P(B)": "0.60"}
    assert SOL["show"] == ["P(B | A) × P(A) = 0.8 × 0.6 = 0.48", "P(B) = 0.8 × 0.6 + 0.3 × 0.4 = 0.48 + 0.12 = 0.60", "P(A | B) = 0.48 / 0.60 = 0.80"]


def test_good_words_pass():
    allowed = {"0.80", "0.8", "0.6", "0.60", "0.48", "0.12", "0.3", "0.4"}
    assert fv.problems(GOOD, allowed, SOL, PARTS) == []


def test_checks_catch_the_slips_the_model_made():
    allowed = {"0.80"}
    m = GOOD["meanings"]
    swapped = GOOD | {"meanings": [m[0], m[0], m[2], m[3]]}
    assert any("does not say posit then succe" in p for p in fv.problems(swapped, allowed, SOL, PARTS))
    conditioned = GOOD | {"meanings": [*m[:3], "chance of positive if failure"]}
    assert any("no condition" in p for p in fv.problems(conditioned, allowed, SOL, PARTS))
    invented = GOOD | {"answer": "It is 0.91."}
    assert any("0.91" in p for p in fv.problems(invented, allowed, SOL, PARTS))
    symbols = GOOD | {"recap": ["Use P(A|B) here."]}
    assert any("formula symbols" in p for p in fv.problems(symbols, allowed, SOL, PARTS))
    analogy = GOOD | {"hook": "Do you carry an umbrella?"}
    assert any("does not set up the case" in p for p in fv.problems(analogy, allowed, SOL, PARTS))
