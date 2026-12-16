"""D8 (docs/dev/SPEC_FREEZE.md): a parameter holding a list is a comma-separated
string, with the format ``spec/README.md`` writes down. The built-ins read it
alike: spaces around an item ignored, empty items skipped."""

from meegxer.core.review import point_words
from meegxer.nodes.actions import parse_keys
from meegxer.nodes.decoding import parse_classes
from meegxer.nodes.features import parse_bands
from meegxer.nodes.ssvep import parse_frequencies


def test_lists_are_comma_separated_spaces_and_empty_items_ignored() -> None:
    assert parse_frequencies("8, 10,12,") == parse_frequencies("8,10,12") == [
        8.0, 10.0, 12.0]  # fmt: skip
    assert parse_classes(" left ,right,, ") == ["left", "right"]
    assert point_words({"points": "spike , ,sharp wave"}) == ("spike", "sharp wave")


def test_items_with_parts_are_label_value_or_name_low_high() -> None:
    assert parse_keys("pred_left = left, pred_right=right,") == {
        "pred_left": "left", "pred_right": "right"}  # fmt: skip
    assert parse_bands(" alpha:8-13 ,beta:13-30,") == [
        ("alpha", 8.0, 13.0), ("beta", 13.0, 30.0)]  # fmt: skip
