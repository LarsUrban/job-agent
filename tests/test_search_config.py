from datetime import date

import pytest

from search_config import SearchConfigError, load_search_config, parse_search_config


def minimal(**extra):
    data = {
        "countries": ["DE"],
        "tracks": [{"name": "science", "roles": "scientists", "queries": []}],
    }
    data.update(extra)
    return data


def test_example_config_loads_new_fields():
    config = load_search_config()
    track = config.get_track("data")
    assert "forecasting" in track.description
    assert track.every_days == 1
    assert config.min_score_for_board == 4
    assert config.min_score_other_countries == 8


def test_defaults_without_new_fields():
    config = parse_search_config(minimal())
    track = config.tracks[0]
    assert track.description == "scientists"
    assert track.every_days == 1
    assert config.other_countries == frozenset()
    assert config.min_score_for_board == 0


def test_description_is_one_line():
    data = minimal()
    data["tracks"][0]["description"] = "\nFirst line\n  second line\n"
    assert parse_search_config(data).tracks[0].description == "First line second line"


@pytest.mark.parametrize("value", [0, -1, "7", True])
def test_invalid_every_days(value):
    data = minimal()
    data["tracks"][0]["every_days"] = value
    with pytest.raises(SearchConfigError):
        parse_search_config(data)


def test_is_due_weekly():
    data = minimal()
    data["tracks"][0]["every_days"] = 7
    track = parse_search_config(data).tracks[0]
    start = date(2026, 12, 7)
    due_days = [day for day in range(14) if track.is_due(date.fromordinal(start.toordinal() + day))]
    assert len(due_days) == 2
    assert due_days[1] - due_days[0] == 7


def test_other_countries_and_board():
    config = parse_search_config(
        minimal(other_countries=["gb", "DE"], scores={"board": 4, "other_countries": 8})
    )
    assert config.other_countries == frozenset({"GB"})
    assert config.accepted_countries == frozenset({"DE", "GB"})
    assert config.is_on_board(4, "DE")
    assert not config.is_on_board(3, "DE")
    assert not config.is_on_board(7, "GB")
    assert config.is_on_board(8, "GB")


def test_invalid_other_country():
    with pytest.raises(SearchConfigError):
        parse_search_config(minimal(other_countries=["USA"]))
