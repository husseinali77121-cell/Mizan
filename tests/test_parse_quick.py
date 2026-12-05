from datetime import date
import logic

T = date(2026, 12, 5)


def q(text):
    return logic.parse_quick(text, logic.empty_db(), T)


def test_thousands_separator_comma():
    assert q("1,500 ايجار")["amount"] == 1500


def test_thousands_separator_dot_and_arabic():
    assert q("1.500 ايجار")["amount"] == 1500
    assert q("١٬٥٠٠ ايجار")["amount"] == 1500
    assert q("12,000 مرتب")["amount"] == 12000
    assert q("1,250,000 عربية")["amount"] == 1250000


def test_decimals_still_work():
    assert q("12.5 عيش")["amount"] == 12.5
    assert q("12,5 عيش")["amount"] == 12.5
    assert q("٢٫٧٥ مية")["amount"] == 2.75


def test_plain_and_dates():
    e = q("تاكسي 60 امبارح")
    assert e["amount"] == 60 and e["date"] == "2026-12-04" and e["cat"] == "transport"
    assert q("150 أكل")["cat"] == "food"


def test_no_amount_or_zero():
    assert q("أكل") is None
    assert q("0 أكل") is None
