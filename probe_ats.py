"""Find out which applicant tracking system (ATS) each target company uses.

For every company, a few candidate board names (slugs) are tried against the
public job APIs of Greenhouse, Lever, Ashby, Personio, SmartRecruiters,
Workable and Recruitee. Every hit is printed with the number of open postings
found. Companies that are already set up in careers.py are not listed here.

Usage:
    uv run probe_ats.py
"""

from concurrent.futures import ThreadPoolExecutor

import requests

TIMEOUT_SECONDS = 10
PARALLEL_COMPANIES = 8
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
    "Tubulis": ["tubulis", "tubulis-gmbh"],
    "Proteros": ["proteros", "proteros-biostructures"],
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
    "planqc": ["planqc", "planqc-gmbh"],
    # Consulting
    "d-fine": ["dfine", "d-fine"],
    "Oliver Wyman": ["oliverwymangroup", "marshmclennan"],
    "Kearney": ["kearney", "atkearney"],
    "Strategy&": ["strategyand", "pwc"],
    "Simon-Kucher": ["simonkucher", "simon-kucher"],
    "Catenion": ["catenion"],
    "ZS Associates": ["zsassociates", "zs"],
    "Putnam": ["putnam", "putnamassociates"],
    "Alcimed": ["alcimed"],
    # GPU, HPC and simulation software
    "NVIDIA": ["nvidia"],
    "AMD": ["amd"],
    "Intel": ["intel"],
    "Synopsys": ["synopsys"],
    "Cadence": ["cadence", "cadencedesign"],
    "MathWorks": ["mathworks"],
    # AI labs and AI companies
    "Google": ["google"],
    "Google DeepMind": ["deepmind", "googledeepmind"],
    "Anthropic": ["anthropic"],
    "OpenAI": ["openai"],
    "Microsoft": ["microsoft"],
    "IBM Research": ["ibm"],
    "Aleph Alpha": ["alephalpha", "aleph-alpha"],
    "DeepL": ["deepl"],
    "Black Forest Labs": ["blackforestlabs", "bfl", "black-forest-labs"],
    "Helsing": ["helsing"],
    # Tech with research teams in Munich
    "Apple": ["apple"],
    "Celonis": ["celonis"],
    "Siemens": ["siemens"],
    "Infineon": ["infineon"],
    "Rohde & Schwarz": ["rohdeschwarz", "rohde-schwarz"],
    "Quantinuum": ["quantinuum"],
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


def probe_workable(slug: str) -> int | None:
    response = fetch(f"https://apply.workable.com/api/v1/widget/accounts/{slug}")
    if response is None or response.status_code != 200:
        return None
    data = response.json()
    if not isinstance(data, dict) or "jobs" not in data:
        return None
    return len(data["jobs"])


def probe_recruitee(slug: str) -> int | None:
    response = fetch(f"https://{slug}.recruitee.com/api/offers/")
    if response is None or response.status_code != 200:
        return None
    data = response.json()
    if not isinstance(data, dict) or "offers" not in data:
        return None
    return len(data["offers"])


ATS_PROBES = {
    "Greenhouse": probe_greenhouse,
    "Lever": probe_lever,
    "Ashby": probe_ashby,
    "Personio": probe_personio,
    "SmartRecruiters": probe_smartrecruiters,
    "Workable": probe_workable,
    "Recruitee": probe_recruitee,
}


def probe_company(slugs: list[str]) -> list[str]:
    """Return a description of every ATS board found for the given slugs."""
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
    return hits


def main() -> None:
    companies = list(TARGET_COMPANIES)
    with ThreadPoolExecutor(max_workers=PARALLEL_COMPANIES) as executor:
        all_hits = list(executor.map(probe_company, TARGET_COMPANIES.values()))

    companies_without_hit = []
    for company, hits in zip(companies, all_hits, strict=True):
        if hits:
            print(f"{company}: " + ", ".join(hits))
        else:
            companies_without_hit.append(company)

    print("\nNo hit:")
    for company in companies_without_hit:
        print(f"  {company}")


if __name__ == "__main__":
    main()
