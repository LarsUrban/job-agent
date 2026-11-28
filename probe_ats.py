"""Find out which applicant tracking system (ATS) a company uses.

Give company names on the command line or in a text file (one per line).
For every company, a few board names (slugs) are derived from the name and
tried against the public job APIs of Greenhouse, Lever, Ashby, Personio,
SmartRecruiters, Workable and Recruitee. Every hit is printed together with a
ready-made entry for career_boards.toml.

Extra slugs can be given after a colon, for example "Kipu Quantum: kipu".
The printed entries get the first track from the search settings
(search_config.toml) as category, or the track given with --track.

Usage:
    uv run probe_ats.py "Black Forest Labs" Helsing
    uv run probe_ats.py --file companies.txt --track consulting
"""

import argparse
import re
from concurrent.futures import ThreadPoolExecutor

import requests

from search_config import load_search_config

TIMEOUT_SECONDS = 10
PARALLEL_COMPANIES = 4
HEADERS = {"User-Agent": "job-agent ATS probe"}
LEGAL_SUFFIXES = {"gmbh", "ag", "se", "inc", "ltd", "llc", "kg", "co", "sa"}


def candidate_slugs(company: str) -> list[str]:
    """Return likely board names for a company, for example "Black Forest Labs"."""
    name, _, extra = company.partition(":")
    words = [
        word
        for word in re.findall(r"[a-z0-9]+", name.lower())
        if word not in LEGAL_SUFFIXES
    ]
    joined = "".join(words)
    hyphenated = "-".join(words)
    slugs = [slug.strip() for slug in extra.split(",") if slug.strip()]
    slugs += [joined, hyphenated, f"{hyphenated}-gmbh", f"{joined}gmbh"]
    return list(dict.fromkeys(slug for slug in slugs if slug))


def fetch(url: str) -> requests.Response | None:
    """Return the response for a URL, or None on network errors."""
    try:
        return requests.get(
            url, headers=HEADERS, timeout=TIMEOUT_SECONDS, allow_redirects=False
        )
    except requests.RequestException:
        return None


def probe_greenhouse(slug: str) -> int | None:
    response = fetch(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
    if response is None or response.status_code != 200:
        return None
    return len(response.json().get("jobs", []))


def probe_lever(slug: str) -> int | None:
    response = fetch(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    if response is None or response.status_code != 200:
        return None
    postings = response.json()
    return len(postings) if isinstance(postings, list) else None


def probe_ashby(slug: str) -> int | None:
    response = fetch(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    if response is None or response.status_code != 200:
        return None
    data = response.json()
    if not isinstance(data, dict) or "jobs" not in data:
        return None
    return len(data["jobs"])


def probe_personio(slug: str) -> int | None:
    for domain in ("de", "com"):
        response = fetch(f"https://{slug}.jobs.personio.{domain}/xml")
        if response is None or response.status_code != 200:
            continue
        if "<workzag-jobs" in response.text:
            return response.text.count("<position>")
    return None


def probe_smartrecruiters(slug: str) -> int | None:
    response = fetch(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings")
    if response is None or response.status_code != 200:
        return None
    # SmartRecruiters answers for any name, so only boards with jobs count.
    total_found = response.json().get("totalFound", 0)
    return total_found if total_found > 0 else None


def probe_workable(slug: str) -> int | None:
    response = fetch(f"https://apply.workable.com/api/v1/widget/accounts/{slug}")
    if response is None or response.status_code != 200:
        return None
    data = response.json()
    # Workable answers for any name, so only boards with jobs count.
    if not isinstance(data, dict) or not data.get("jobs"):
        return None
    return len(data["jobs"])


def probe_recruitee(slug: str) -> int | None:
    response = fetch(f"https://{slug}.recruitee.com/api/offers/")
    if response is None or response.status_code != 200:
        return None
    data = response.json()
    # Old Recruitee accounts stay reachable, so only boards with jobs count.
    if not isinstance(data, dict) or not data.get("offers"):
        return None
    return len(data["offers"])


# Keys are the ats names used in career_boards.toml.
ATS_PROBES = {
    "greenhouse": probe_greenhouse,
    "lever": probe_lever,
    "ashby": probe_ashby,
    "personio": probe_personio,
    "smartrecruiters": probe_smartrecruiters,
    "workable": probe_workable,
    "recruitee": probe_recruitee,
}
SUPPORTED_BY_CAREERS = {"greenhouse", "lever", "ashby", "personio", "smartrecruiters"}


def probe_company(company: str) -> list[tuple[str, str, int]]:
    """Return (ats, slug, job count) for every board found for one company."""
    hits = []
    for ats_name, probe in ATS_PROBES.items():
        for slug in candidate_slugs(company):
            try:
                job_count = probe(slug)
            except ValueError:
                # The board answered, but not with the expected JSON.
                job_count = None
            if job_count is not None:
                hits.append((ats_name, slug, job_count))
    return hits


def toml_entry(company: str, ats_name: str, slug: str, track: str) -> str:
    return (
        "[[boards]]\n"
        f'company = "{company}"\n'
        f'ats = "{ats_name}"\n'
        f'slug = "{slug}"\n'
        f'category = "{track}"\n'
    )


def read_companies(arguments: argparse.Namespace) -> list[str]:
    companies = list(arguments.companies)
    if arguments.file:
        with open(arguments.file, encoding="utf-8") as company_file:
            for line in company_file:
                line = line.split("#")[0].strip()
                if line:
                    companies.append(line)
    return companies


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("companies", nargs="*", help="company names to probe")
    parser.add_argument("--file", help="text file with one company per line")
    parser.add_argument(
        "--track",
        help="track for the printed entries, by default the first track "
        "in the search settings",
    )
    arguments = parser.parse_args()
    companies = read_companies(arguments)
    if not companies:
        parser.error("give at least one company name or --file")
    config = load_search_config()
    track = arguments.track or config.track_names[0]
    if track not in config.track_names:
        parser.error(f"unknown track '{track}', known are {', '.join(config.track_names)}")

    with ThreadPoolExecutor(max_workers=PARALLEL_COMPANIES) as executor:
        all_hits = list(executor.map(probe_company, companies))

    entries = []
    companies_without_hit = []
    for company, hits in zip(companies, all_hits, strict=True):
        name = company.partition(":")[0].strip()
        if not hits:
            companies_without_hit.append(name)
            continue
        print(f"{name}: " + ", ".join(f"{a} '{s}' ({n} jobs)" for a, s, n in hits))
        ats_name, slug, _ = max(hits, key=lambda hit: hit[2])
        if ats_name in SUPPORTED_BY_CAREERS:
            entries.append(toml_entry(name, ats_name, slug, track))
        else:
            print(f"   ({ats_name} is not supported by careers.py yet)")

    if companies_without_hit:
        print("\nNo hit: " + ", ".join(companies_without_hit))
    if entries:
        print("\nEntries for career_boards.toml (check the category):\n")
        print("\n".join(entries))


if __name__ == "__main__":
    main()
