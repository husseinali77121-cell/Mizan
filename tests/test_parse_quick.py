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


def test_a_number_that_belongs_to_the_word_before_it_is_not_the_price():
    """31 ديسمبر: "ايجار 3500 شهر 1" كانت بتتسجل جنيه واحد، و"مواصلات 200 يوم 3" كانت بتترفض."""
    for text, amount in (("ايجار 3500 شهر 1", 3500), ("ايجار ٣٥٠٠ شهر ١", 3500), ("ايجار 1500 شهر 1 2027", 1500), ("ايجار شهر 1 3500", 3500),
                         ("ايجار شهر 1 ب 3500", 3500), ("مواصلات 200 يوم 3", 200), ("يوم 28 اكل 150", 150), ("اكل 150 يوم 28", 150),
                         ("مصروف يوم 200", 200), ("غدا 600 فرد 4", 600), ("جيم 300 مرة 3", 300), ("درس 200 اسبوع 2", 200),
                         ("درس 300 ساعة 2", 300), ("دوا 120 علبة 1", 120), ("لبن 120 علبة 3", 120), ("اقساط 1,250 شهر 3", 1250),
                         # الكمية الأول والمبلغ بعدها: زي ما كانت
                         ("قسط 2 شهر 800", 800), ("درس 2 ساعة 300", 300), ("3 ايام اكل 450", 450), ("غدا 600 4 افراد", 600),
                         ("1000 جرام لحمة 450", 450), ("عيش 20 رغيف 10", 10), ("12 علبة 10", 10), ("نت 400 شهر 1 جنيه", 1)):
        assert q(text)["amount"] == amount, text


def test_a_date_or_a_year_is_not_the_price():
    for text in ("اكل 150 3/1/2027", "اكل 150 يوم 3/1", "150 اكل 28/12", "اشتراك 150 سنة 2027"):
        assert q(text)["amount"] == 150, text
    assert q("مصاريف 2025")["amount"] == 2025 and q("لحمة 1/2 كيلو 200")["amount"] == 200


def test_grams_and_pounds_are_written_the_same():
    for text, amount in (("500 جم جبنة 90", 90), ("بن 180 جنيه 250 جم", 180), ("50 جم تاكسي", 50), ("50 ج.م تاكسي", 50), ("تاكسي 50 جم 3 افراد", 50)):
        assert q(text)["amount"] == amount, text


def test_a_close_call_is_said():
    for text in ("عيش 20 رغيف 10", "12 علبة 10", "اكل 150 يوم 28"):
        assert logic.quick_amounts(text)[1], text
    for text in ("ايجار 3500 شهر 1", "مواصلات 200 يوم 3", "3 علب لبن 120"):
        assert not logic.quick_amounts(text)[1], text


def test_a_big_number_before_a_weight_is_not_dropped_in_silence():
    """31 ديسمبر: "لحمة 400 كيلو 2" كانت بتتسجل جنيهين من غير تنبيه."""
    for text, amount in (("لحمة 400 كيلو 2", 400), ("لحمة ٤٠٠ كيلو ٢", 400), ("بنزين 300 لتر 20", 300), ("موز 45 ك 2", 45), ("لحمة 400 كيلو ضاني 2", 400),
                         ("رز 350 كيلو 10 امبارح", 350), ("قماش 500 متر 3", 500), ("غدا 150 وجبة فراخ 2", 150),
                         # الرقمين قريبين من بعض أو المبلغ مكتوب صريح: زي ما كان، ومعاه تنبيه
                         ("سلك 100 متر 90", 90), ("طماطم 15 كيلو 20", 20), ("20 رغيف عيش 10", 10), ("لحمة 400 كيلو 2 جنيه", 2), ("لحمة 200 جرام 2", 2)):
        assert q(text)["amount"] == amount and logic.quick_amounts(text)[1], text
    for text, amount in (("لحمة 2 كيلو 400", 400), ("لحمة 400 2 كيلو", 400), ("٢ كيلو تفاح ١٢٠", 120), ("بنزين 20 لتر 300", 300), ("رز 10 كيلو 350", 350),
                         ("جبنة 500 جرام 90", 90), ("جبنة 250 جم 60", 60), ("مية 500 مل 25", 25), ("طماطم 30 كيلو", 30), ("لحمة 400 كيلو", 400),
                         ("لحمة 400 جنيه كيلو 2", 400), ("لحمة 2 كيلو بـ400", 400), ("12 علبة عصير 120", 120)):
        assert q(text)["amount"] == amount and not logic.quick_amounts(text)[1], text


def test_thousands_with_a_fraction():
    for text in ("ايجار 1,250.50", "1.250,50 ايجار", "ايجار ١٬٢٥٠٫٥٠", "ايجار 1,250.5"):
        e = q(text)
        assert (e["amount"], e["note"]) == (1250.5, "ايجار") and not logic.quick_amounts(text)[1], text
    for text, amount in (("1,250 ايجار", 1250), ("12.5 تاكسي", 12.5), ("12,5 تاكسي", 12.5), ("1,250,500 شقة", 1250500)):
        assert q(text)["amount"] == amount, text
