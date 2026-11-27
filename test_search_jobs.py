from search import search_jobs

jobs = search_jobs(
    "Job posting: we are hiring a Computational Chemist in Munich, apply now"
)

for job in jobs:
    print(f"{job['posted_date']} | {job['title'][:70]}")
    print(f"           {job['url']}")
    print(f"           text length: {len(job['text'])} characters")
