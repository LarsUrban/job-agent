# Checks SAME_POSITION_PROMPT with the real model. Costs one model call per
# case and uses a temporary cache, so jobs.db is not touched.
# Run with: uv run python test_same_position_live.py
import tempfile
from pathlib import Path

import duplicates
import job_store

QUANTUM = {
    "title": "Machine Learning Scientist - Quantum Chemistry",
    "location": "Basel, Basel-Stadt",
    "salary": "99 - 154 CHF",
}

# (new title, candidate title, expected match) at the same company, location
# and salary unknown, as is common in Notion
TITLE_PAIRS = [
    # Same position written differently
    ("Wissenschaftler Maschinelles Lernen Quantenchemie (m/w/d)", QUANTUM["title"], True),
    ("ML Scientist Quantum Chemistry (m/f/d), Basel", QUANTUM["title"], True),
    # Different level, counted by the salary rule in job_store, not by the model
    ("Senior Quantum Chemistry ML Scientist", QUANTUM["title"], False),
    # Counterexamples from the Notion dry run on 28.11.2026
    ("Expert Global Marketing & Communications - Sales Support",
     "Praktikum Global Marketing & Communications / Sales Support", False),
    ("Senior Consultant/Project Manager im Bereich insolvenznahe Beratung",
     "(Senior) Consultant/Project Manager im Bereich Restructuring & Turnaround", False),
    ("Senior Consultant AI & Data", "Consulting Intern AI & Data", False),
    ("Lead Deployment Engineer", "Associate Deployment Engineer", False),
    ("Lead Deployment Architect", "Associate Deployment Engineer", False),
    ("Senior Deployment Engineer", "Associate Deployment Engineer", False),
    ("Senior Applied Value Engineer", "Associate Applied (AI) Value Engineer (DACH)", False),
    ("Senior Applied AI Solution Engineer", "Associate (AI) Solution Consultant", False),
    ("Senior Presales and Solution Consultant", "Lead Solution Consultant", False),
    ("Senior Value Engineer - CPG/Retail", "Director, Value Engineering (DACH) - CPG/Retail", False),
    ("Incident Manager - Detection & Response", "Senior/Staff Security Engineer, Detection & Response", False),
    ("Forward Deployed Engineer", "Manager, Forward Deployed Engineering", False),
    ("Technical Deployment Lead", "Manager, Forward Deployed Engineering", False),
    ("Applied AI Engineer, Large Enterprise", "Applied AI Architect, Large Enterprise", False),
    ("Manager, Applied AI Engineering (Codex)", "Applied AI Engineer, Codex", False),
    ("Manager, Applied AI Architects", "Applied AI Architect", False),
]

# Cases where location or salary decide
FULL_CASES = [
    ("repost, same salary",
     {"title": "Senior Quantum Chemistry ML Scientist", "location": "Basel", "salary": "99,000 - 154,000 CHF"},
     QUANTUM, False),
    ("same title, other salary",
     {"title": "ML Scientist, Quantum Chemistry", "location": "Basel", "salary": "150 - 220 CHF"},
     QUANTUM, False),
    ("same title, salary unknown",
     {"title": "ML Scientist, Quantum Chemistry", "location": "Basel", "salary": None},
     QUANTUM, True),
]


def main():
    job_store.DB_PATH = str(Path(tempfile.mkdtemp()) / "jobs.db")
    duplicates.init_pair_cache()
    cases = [
        (f"{new} <> {candidate}", {"title": new}, {"title": candidate}, expected)
        for new, candidate, expected in TITLE_PAIRS
    ] + FULL_CASES
    failures = 0
    for name, job, candidate, expected in cases:
        found = duplicates.find_same_position(job, [candidate]) is not None
        ok = found == expected
        failures += not ok
        print(f"{'ok  ' if ok else 'FAIL'} expected {expected!s:<5} got {found!s:<5} {name}")
    print(f"{len(cases) - failures} of {len(cases)} as expected")


if __name__ == "__main__":
    main()
