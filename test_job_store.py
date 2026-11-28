from job_store import main_city, parse_salary_range, same_city, same_salary_range


def test_parse_salary_range():
    cases = {
        "99 - 154 CHF": (99000, 154000, "CHF"),
        "99,000 - 154,000 CHF": (99000, 154000, "CHF"),
        "99.000 bis 154.000 CHF": (99000, 154000, "CHF"),
        "CHF65,870.00 - CHF122,330.00": (65870, 122330, "CHF"),
        "66.900,00 bis 73.200,00 EUR brutto pro Jahr": (66900, 73200, "EUR"),
        "29 662 – 33 448 €": (29662, 33448, "EUR"),
        "~90'000 CHF": (90000, 90000, "CHF"),
        "$95k–194k / year": (95000, 194000, "USD"),
        "$105K – $235K /yr": (105000, 235000, "USD"),
        "USD 105.000 - 235.000 / Jahr": (105000, 235000, "USD"),
        "ab 75.000€ brutto/Jahr": (75000, 75000, "EUR"),
        "€77,600–93,900 / year": (77600, 93900, "EUR"),
        "EUR 6,811-6,811 / year": (6811, 6811, "EUR"),
        "CHF 120,000 - 150,000 plus 15% bonus": (120000, 150000, "CHF"),
    }
    for text, expected in cases.items():
        assert parse_salary_range(text) == expected, (text, parse_salary_range(text))


def test_parse_salary_range_without_amount():
    for text in ["Competitive", "E 13 TV-L", "Pay grade 13 TV-L (100%)", "m 5500 - 7000", "", None]:
        assert parse_salary_range(text) is None, text


def test_same_salary_range():
    assert same_salary_range("99 - 154 CHF", "99,000 - 154,000 CHF")
    assert same_salary_range("99 - 154 CHF", "99.000 bis 154.000 CHF")
    assert not same_salary_range("99 - 154 CHF", "99 - 154 EUR")
    assert not same_salary_range("99 - 154 CHF", "99 - 160 CHF")
    assert not same_salary_range("Competitive", "Competitive")
    assert not same_salary_range(None, None)


def test_main_city():
    cases = {
        "Basel, Basel-Stadt": "basel",
        "Basel, Switzerland": "basel",
        "München": "munich",
        "Munich, Bavaria, Germany": "munich",
        "Zürich": "zurich",
        "Gießen": "giessen",
        "Taufkirchen / Ottobrunn, München Area, Germany": "taufkirchen",
        "Hamburg, Bremen, or Filton": "hamburg",
        "Berlin, Germany · Amsterdam, Netherlands": "berlin",
        "Dübendorf": "dubendorf",
    }
    for text, expected in cases.items():
        assert main_city(text) == expected, (text, main_city(text))


def test_same_city():
    assert same_city("Basel, Basel-Stadt", "Basel")
    assert same_city("München, Bayern", "Munich, Germany")
    assert not same_city("Basel", "Zürich")
    assert not same_city("Remote", "Remote")
    assert not same_city("", "")
    assert not same_city(None, "Basel")


if __name__ == "__main__":
    for name, function in list(globals().items()):
        if name.startswith("test_"):
            function()
            print(f"ok  {name}")
