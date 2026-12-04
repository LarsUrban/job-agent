"""Read the search settings of the job agent from a TOML file.

The settings describe what the agent searches for: the tracks (kinds of jobs,
each with its own Exa search texts, a description used to sort jobs into
tracks and a search interval), the preferred and further accepted countries,
the region named in generated searches, the fit score thresholds and the track
for LinkedIn job alerts. See search_config.example.toml for the format.

The path of the file is taken from the environment variable
SEARCH_CONFIG_PATH, by default ../job-agent-data/search_config.toml.

Usage for a quick check of the file:
    uv run search_config.py
"""

import os
import tomllib
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path

DEFAULT_CONFIG_PATH = (
    Path(__file__).resolve().parent.parent / "job-agent-data" / "search_config.toml"
)
NOTION_COLORS = {
    "default",
    "gray",
    "brown",
    "orange",
    "yellow",
    "green",
    "blue",
    "purple",
    "pink",
    "red",
}
DEFAULT_ROLES = "experienced professionals"
DEFAULT_SCORES = {"show": 5, "notify": 6, "remind": 7, "other_countries": 8, "board": 0}


class SearchConfigError(Exception):
    """Raised when the search settings are missing or invalid."""


@dataclass(frozen=True)
class Track:
    name: str
    color: str
    roles: str
    queries: tuple[str, ...]
    # Tells the model which jobs belong to this track. Defaults to roles.
    description: str = ""
    # The track's searches run only every this many days.
    every_days: int = 1

    def is_due(self, day=None):
        """True on the days on which this track's searches run."""
        day = day or date.today()
        return day.toordinal() % self.every_days == 0


@dataclass(frozen=True)
class SearchConfig:
    tracks: tuple[Track, ...]
    countries: frozenset[str]
    region: str
    location_keywords: tuple[str, ...]
    min_score_to_show: int
    min_score_to_notify: int
    min_score_to_remind: int
    linkedin_track: str
    # Further accepted countries. Jobs there are scored, but only reach the
    # board and the email with at least min_score_other_countries.
    other_countries: frozenset[str] = frozenset()
    min_score_other_countries: int = DEFAULT_SCORES["other_countries"]
    # Jobs below this score stay in jobs.db and are not written to the board.
    min_score_for_board: int = DEFAULT_SCORES["board"]

    @property
    def accepted_countries(self):
        return self.countries | self.other_countries

    def is_on_board(self, fit_score, country):
        """Whether a scored job goes to the board and may be sent by email."""
        score = fit_score or 0
        if score < self.min_score_for_board:
            return False
        if country not in self.countries and score < self.min_score_other_countries:
            return False
        return True

    @property
    def track_names(self):
        return [track.name for track in self.tracks]

    def get_track(self, name):
        for track in self.tracks:
            if track.name == name:
                return track
        raise SearchConfigError(
            f"Unknown track {name!r}, known tracks are {', '.join(self.track_names)}"
        )


def config_path():
    return Path(os.environ.get("SEARCH_CONFIG_PATH", str(DEFAULT_CONFIG_PATH)))


def require_string_list(value, field_name):
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise SearchConfigError(f"{field_name} must be a list of strings")
    return [item.strip() for item in value if item.strip()]


def parse_track(data, index):
    label = f"tracks[{index}]"
    if not isinstance(data, dict):
        raise SearchConfigError(f"{label} must be a table")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise SearchConfigError(f"{label} needs a name")
    name = name.strip()
    color = data.get("color", "default")
    if color not in NOTION_COLORS:
        raise SearchConfigError(
            f"Track {name!r} has color {color!r}, allowed are "
            f"{', '.join(sorted(NOTION_COLORS))}"
        )
    roles = data.get("roles", DEFAULT_ROLES)
    if not isinstance(roles, str) or not roles.strip():
        raise SearchConfigError(f"Track {name!r} has an empty roles text")
    queries = require_string_list(data.get("queries", []), f"Track {name!r} queries")
    description = data.get("description", roles)
    if not isinstance(description, str) or not description.strip():
        raise SearchConfigError(f"Track {name!r} has an empty description")
    every_days = data.get("every_days", 1)
    if not isinstance(every_days, int) or isinstance(every_days, bool) or every_days < 1:
        raise SearchConfigError(f"Track {name!r}: every_days must be a whole number of at least 1")
    return Track(
        name=name,
        color=color,
        roles=roles.strip(),
        queries=tuple(queries),
        description=" ".join(description.split()),
        every_days=every_days,
    )


def parse_countries(value, field_name):
    countries = [country.upper() for country in require_string_list(value, field_name)]
    invalid_countries = [country for country in countries if len(country) != 2]
    if invalid_countries:
        raise SearchConfigError(
            f"{field_name} must be two letter codes, invalid: {', '.join(invalid_countries)}"
        )
    return countries


def parse_search_config(data):
    """Check the raw TOML data and turn it into a SearchConfig."""
    raw_tracks = data.get("tracks")
    if not isinstance(raw_tracks, list) or not raw_tracks:
        raise SearchConfigError("At least one [[tracks]] entry is needed")
    tracks = [parse_track(raw_track, index) for index, raw_track in enumerate(raw_tracks)]
    names = [track.name for track in tracks]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise SearchConfigError(f"Track names must be unique, repeated: {', '.join(duplicates)}")

    countries = parse_countries(data.get("countries", []), "countries")
    if not countries:
        raise SearchConfigError("countries must list at least one country code")
    other_countries = parse_countries(data.get("other_countries", []), "other_countries")

    region = data.get("region", "")
    if not isinstance(region, str):
        raise SearchConfigError("region must be a text, for example \"Germany\"")

    location_keywords = require_string_list(
        data.get("location_keywords", []), "location_keywords"
    )

    raw_scores = data.get("scores", {})
    if not isinstance(raw_scores, dict):
        raise SearchConfigError("[scores] must be a table")
    scores = {}
    for key, default in DEFAULT_SCORES.items():
        value = raw_scores.get(key, default)
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 10:
            raise SearchConfigError(f"scores.{key} must be a whole number from 0 to 10")
        scores[key] = value

    raw_linkedin = data.get("linkedin", {})
    if not isinstance(raw_linkedin, dict):
        raise SearchConfigError("[linkedin] must be a table")
    linkedin_track = raw_linkedin.get("track", names[0])
    if linkedin_track not in names:
        raise SearchConfigError(
            f"linkedin.track {linkedin_track!r} is not one of the tracks {', '.join(names)}"
        )

    return SearchConfig(
        tracks=tuple(tracks),
        countries=frozenset(countries),
        region=region.strip(),
        location_keywords=tuple(keyword.lower() for keyword in location_keywords),
        min_score_to_show=scores["show"],
        min_score_to_notify=scores["notify"],
        min_score_to_remind=scores["remind"],
        linkedin_track=linkedin_track,
        other_countries=frozenset(other_countries) - frozenset(countries),
        min_score_other_countries=scores["other_countries"],
        min_score_for_board=scores["board"],
    )


@cache
def load_search_config():
    """Read and check the search settings file once per run."""
    path = config_path()
    if not path.exists():
        raise SearchConfigError(
            f"No search settings at {path}. Copy search_config.example.toml there "
            "and edit it, or set SEARCH_CONFIG_PATH."
        )
    with path.open("rb") as config_file:
        try:
            data = tomllib.load(config_file)
        except tomllib.TOMLDecodeError as error:
            raise SearchConfigError(f"{path} is not valid TOML: {error}") from error
    try:
        return parse_search_config(data)
    except SearchConfigError as error:
        raise SearchConfigError(f"{path}: {error}") from error


if __name__ == "__main__":
    config = load_search_config()
    print(f"Settings from {config_path()}")
    print(f"Countries: {', '.join(sorted(config.countries))}")
    print(f"Other countries: {', '.join(sorted(config.other_countries)) or '(none)'}")
    print(f"Region: {config.region or '(none)'}")
    print(f"Location keywords: {len(config.location_keywords)}")
    print(
        f"Scores: show {config.min_score_to_show}, notify {config.min_score_to_notify}, "
        f"remind {config.min_score_to_remind}, other countries "
        f"{config.min_score_other_countries}, board {config.min_score_for_board}"
    )
    print(f"LinkedIn track: {config.linkedin_track}")
    for track in config.tracks:
        print(
            f"\nTrack {track.name} ({track.color}), every {track.every_days} day(s), "
            f"roles: {track.roles}"
        )
        print(f"  Description: {track.description}")
        for query in track.queries:
            print(f"  {query}")
