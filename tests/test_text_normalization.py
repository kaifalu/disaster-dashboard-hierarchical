from dashboard.geography_matcher import normalize_text


def test_attached_source_footnotes_are_removed() -> None:
    assert normalize_text("St. John County1") == "st john county"
    assert normalize_text("City2 of New Orleans") == "city of new orleans"


def test_common_name_forms_are_normalized() -> None:
    assert normalize_text("Mount Vernon") == "mt vernon"
    assert normalize_text("Saint Tammany Parish") == "st tammany parish"
