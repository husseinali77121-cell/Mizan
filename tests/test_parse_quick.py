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


def test_a_quantity_is_not_the_price():
    for text, amount, note in (("٢ كيلو تفاح ١٢٠", 120, "2 كيلو تفاح"), ("تفاح 2 كيلو 120", 120, "تفاح 2 كيلو"), ("3 قهوة 45", 45, "3 قهوة"),
                               ("120 جنيه 2 كيلو تفاح", 120, "2 كيلو تفاح"), ("2 قهوة بـ30", 30, "2 قهوة"), ("100 أكل 3 أفراد", 100, "أكل 3 أفراد"),
                               ("5 لتر بنزين 1,065", 1065, "5 لتر بنزين"), ("1/2 كيلو بن 90", 90, "1/2 كيلو بن"), ("رصيد 50 01012345678", 50, "رصيد 01012345678")):
        e = q(text)
        assert (e["amount"], e["note"]) == (amount, note), text
    assert q("2 كيلو تفاح") is None                      # مفيش مبلغ: بيتسأل عنه
    assert q("50 علبة سجاير")["amount"] == 50 and q("400 كيلو لحمة")["amount"] == 400


def test_two_possible_amounts_are_said():
    assert logic.quick_amounts("100 أكل 40 تاكسي")[1] and q("100 أكل 40 تاكسي")["amount"] == 100
    assert not logic.quick_amounts("٢ كيلو تفاح ١٢٠")[1] and not logic.quick_amounts("3 قهوة 45")[1]


def test_day_words_with_and_without_hamza():
    for w, d in (("أول إمبارح", 3), ("اول امبارح", 3), ("أول امبارح", 3), ("اول إمبارح", 3), ("أول أمس", 3), ("اول امس", 3),
                 ("إمبارح", 4), ("امبارح", 4), ("أمس", 4), ("امس", 4), ("النهاردة", 5), ("انهارده", 5)):
        for text in (f"50 تاكسي {w}", f"{w} 50 تاكسي"):
            e = q(text)
            assert (e["date"], e["note"], e["cat"]) == (f"2026-12-0{d}", "تاكسي", "transport"), text
    assert q("شمسية 90")["date"] == "2026-12-05"


def test_hamza_and_taa_do_not_change_the_category():
    assert q("90 اشعه")["cat"] == "health" and q("60 فاكهه")["cat"] == "groceries" and q("700 إيجار")["cat"] == q("700 ايجار")["cat"] == "home"
