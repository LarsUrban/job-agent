"""Find out which applicant tracking system (ATS) each target company uses.

For every company, a few candidate board names (slugs) are tried against the
public job APIs of Greenhouse, Lever, Ashby, Personio and SmartRecruiters.
Every hit is printed with the number of open postings found.

Usage:
    uv run probe_ats.py
"""

import requests

TIMEOUT_SECONDS = 10
HEADERS = {"User-Agent": "job-agent ATS probe"}

TARGET_COMPANIES = {
    # Chemistry and materials
    "Wacker Chemie": ["wacker", "wackerchemie", "wacker-chemie"],
    "Linde": ["linde", "lindeplc"],
    "BASF": ["basf"],
    "Evonik": ["evonik"],
    "Covestro": ["covestro"],
    "Merck KGaA": ["merckgroup", "merck", "merckkgaa"],
    "Heraeus": ["heraeus"],
    "Clariant": ["clariant"],
    "Lonza": ["lonza"],
    # Pharma
    "Roche": ["roche"],
    "Novartis": ["novartis"],
    "Sandoz": ["sandoz"],
    "Daiichi Sankyo": ["daiichisankyo", "daiichi-sankyo"],
    "Boehringer Ingelheim": ["boehringeringelheim", "boehringer-ingelheim"],
    "Bayer": ["bayer"],
    "Sanofi": ["sanofi"],
    "Siemens Healthineers": ["siemenshealthineers", "siemens-healthineers"],
    # Biotech
    "Tubulis": ["tubulis"],
    "Proteros": ["proteros"],
    "ITM Isotope Technologies Munich": ["itm", "itm-radiopharma", "itmradiopharma"],
    "BioNTech": ["biontech"],
    "Evotec": ["evotec"],
    # Computational chemistry, quantum software and AI for molecules
    "HQS Quantum Simulations": [
        "hqs",
        "hqsquantumsimulations",
        "hqs-quantum-simulations",
    ],
    "Quantistry": ["quantistry"],
    "Schrodinger": ["schrodinger", "schrodingerinc"],
    "Dassault Systemes (BIOVIA)": ["dassaultsystemes", "3ds"],
    "IQM": ["iqm", "iqmquantumcomputers", "meetiqm"],
    "planqc": ["planqc"],
    "Kipu Quantum": ["kipuquantum", "kipu-quantum"],
    "Aignostics": ["aignostics"],
    "Cradle": ["cradle", "cradlebio"],
    # Consulting
    "Roland Berger": ["rolandberger", "roland-berger"],
    "d-fine": ["dfine", "d-fine"],
    "Oliver Wyman": ["oliverwyman", "oliver-wyman"],
    "Kearney": ["kearney"],
    "Strategy&": ["strategyand"],
    "Simon-Kucher": ["simonkucher", "simon-kucher"],
    "Catenion": ["catenion"],
    "ZS Associates": ["zsassociates", "zs"],
    "Putnam": ["putnam", "putnamassociates"],
    "Alcimed": ["alcimed"],
}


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
    total_found = response.json().get("totalFound", 0)
    return total_found if total_found > 0 else None


ATS_PROBES = {
    "Greenhouse": probe_greenhouse,
    "Lever": probe_lever,
    "Ashby": probe_ashby,
    "Personio": probe_personio,
    "SmartRecruiters": probe_smartrecruiters,
}


def main() -> None:
    companies_without_hit = []
    for company, slugs in TARGET_COMPANIES.items():
        hits = []
        for ats_name, probe in ATS_PROBES.items():
            for slug in slugs:
                try:
                    job_count = probe(slug)
                except ValueError:
                    # The board answered, but not with the expected JSON.
                    job_count = None
                if job_count is not None:
                    hits.append(f"{ats_name} '{slug}' ({job_count} jobs)")
        if hits:
            print(f"{company}: " + ", ".join(hits))
        else:
            companies_without_hit.append(company)

    print("\nNo hit:")
    for company in companies_without_hit:
        print(f"  {company}")


if __name__ == "__main__":
    main()
