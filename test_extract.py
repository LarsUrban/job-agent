from extract import extract_details
from search import search_jobs

jobs = search_jobs(
    "Job posting: we are hiring a Computational Chemist in Munich, apply now",
    num_results=3,
)

for job in jobs:
    details = extract_details(job)
    print(job["url"])
    print("   ", details)
