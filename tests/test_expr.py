import pytest
from softlock.expr import parse, ExprError

def test_empty_is_true():
    assert parse(None).evaluate({}, set()) is True
    assert parse("").evaluate({}, set()) is True

def test_item_and_flag():
    e = parse("key and lever_down")
    assert e.evaluate({"key": 1}, {"lever_down"}) is True
    assert e.evaluate({"key": 1}, set()) is False
    assert e.evaluate({"key": 0}, {"lever_down"}) is False

def test_precedence_and_parens():
    assert parse("a or b and c").evaluate({"a": 1}, set()) is True
    assert parse("(a or b) and c").evaluate({"a": 1}, set()) is False

def test_count_and_not():
    assert parse("key >= 2").evaluate({"key": 2}, set()) is True
    assert parse("key >= 2").evaluate({"key": 1}, set()) is False
    assert parse("not bridge_burned").evaluate({}, {"bridge_burned"}) is False

def test_names():
    assert parse("a and (b >= 2 or not c)").names() == frozenset({"a", "b", "c"})

def test_source():
    assert parse(None).source == "true"
    assert parse("a and b").source == "a and b"

@pytest.mark.parametrize("bad", ["a and", "(a", "a >= x", "a b", "and"])
def test_bad_expression_names_the_text(bad):
    with pytest.raises(ExprError) as e:
        parse(bad)
    assert bad in str(e.value)



@pytest.mark.parametrize("text, negated", [
    ("not a", {"a"}),
    ("not not a", set()),
    ("a and not b", {"b"}),
    ("not (a or b)", {"a", "b"}),
    ("a or not a", {"a"}),
    ("a and b >= 2", set()),
    (None, set()),
])
def test_negated_names(text, negated):
    assert parse(text).negated_names() == frozenset(negated)
