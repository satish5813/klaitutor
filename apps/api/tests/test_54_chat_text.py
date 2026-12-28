from app.routes.help import TRAPS, whole_sentences


def test_fallback_text_keeps_e_g_and_spaces_between_passages():
    out = whole_sentences(["Overwriting a value you still need. Use a new name, e.g. `new_revenue`.", "Keep the old value."])
    assert out == "Overwriting a value you still need. Use a new name, e.g. `new_revenue`. Keep the old value."


def test_mistake_questions_are_recognised():
    assert TRAPS.search("what mistakes should i avoid") and not TRAPS.search("what is a variable")
