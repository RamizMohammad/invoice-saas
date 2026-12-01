from __future__ import annotations

import json

import pytest

from src.extraction.json_cleaner import safe_json_loads
from src.extraction.postprocess.dates import normalize_date
from src.extraction.postprocess.gstin import calculate_gstin_checksum, fix_gstin_checksum, is_valid_gstin
from src.extraction.postprocess.signature import name_matches_supplier, normalise_company_name

VALID = "27AAPFU0939F1ZV"


def test_checksum_of_a_known_gstin():
    assert calculate_gstin_checksum(VALID[:14]) == "V"
    assert is_valid_gstin(VALID)


def test_fix_repairs_check_character_and_position_14():
    assert fix_gstin_checksum("27AAPFU0939F1ZX") == (VALID, True)
    assert fix_gstin_checksum("27AAPFU0939F12V") == (VALID, True)  # position 14 forced to Z
    assert fix_gstin_checksum(VALID) == (VALID, False)


@pytest.mark.parametrize("value", ["", "27AAPFU0939F1Z", "27AAPFU0939F1ZVX", None])
def test_fix_leaves_wrong_length_alone(value):
    assert fix_gstin_checksum(value) == (value, False)


def test_invalid_gstins():
    assert not is_valid_gstin("27AAPFU0939F1ZX")  # bad checksum
    assert not is_valid_gstin("2AAAPFU0939F1ZV")  # bad format
    assert not is_valid_gstin(None)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-11-05", "2026-11-05"),
        ("05-11-2026", "2026-11-05"),
        ("05/11/2026", "2026-11-05"),
        ("05/11/26", "2026-11-05"),
        ("9-Jan-26", "2026-01-09"),
        ("9-January-26", "2026-01-09"),
        ("not a date", ""),
        ("31/02/2026", ""),
        ("", ""),
        (None, ""),
    ],
)
def test_normalize_date(raw, expected):
    assert normalize_date(raw) == expected


def test_company_name_normalisation_and_subset():
    assert normalise_company_name("for M/s. Chennai Poly-Pack Pvt. Ltd.") == "CHENNAI POLY PACK PRIVATE LIMITED"
    assert name_matches_supplier("for Chennai Poly-Pack Pvt. Ltd.", "Chennai Poly Pack Private Limited")
    assert name_matches_supplier("POLY PACK", "Chennai Poly Pack Private Limited")
    assert not name_matches_supplier("Other Co", "Chennai Poly Pack Private Limited")
    assert not name_matches_supplier(None, "Chennai Poly Pack")
    assert normalise_company_name("FORBES LTD") == "FORBES LIMITED"  # "for" lead-in needs a separator


def test_json_cleaner_handles_fences_commas_and_bad_characters():
    raw = '```json\n{"total": "₹100", "items": [1, 2,],}\n```'
    assert safe_json_loads(raw) == {"total": "Rs100", "items": [1, 2]}


def test_json_cleaner_recovers_truncated_output():
    raw = '{"ocr_item_count": 2, "item_info": [{"description": "A", "quantity": 1}, {"description": "B", "quan'
    data = safe_json_loads(raw, context="items")
    assert data["ocr_item_count"] == 2
    assert data["item_info"][0] == {"description": "A", "quantity": 1}


def test_json_cleaner_raises_when_unrecoverable():
    with pytest.raises(json.JSONDecodeError):
        safe_json_loads("no json here at all")
