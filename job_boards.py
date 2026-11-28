from urllib.parse import urlparse

# Sites that list jobs of other employers. Links to them are replaced by the
# employer's own link when the same position is also found there.
# Hosted applicant systems such as Greenhouse, Ashby, Personio, SmartRecruiters,
# Workday, Teamtailor, Workable and Recruitee count as the employer's own site.
JOB_BOARD_DOMAINS = [
    "absolventa.de",
    "academicpositions.com",
    "arbeitnow.com",
    "arbeitsagentur.de",
    "builtin.com",
    "careerservice.kit.edu",
    "chemstars.de",
    "dealroom.co",
    "drjobpro.com",
    "emprego.com",
    "euraxess.ec.europa.eu",
    "eurojobs.ai",
    "evolc.com",
    "finder.work",
    "glassdoor.com",
    "glassdoor.de",
    "goausbildung.com",
    "hitmarker.net",
    "hokify.de",
    "indeed.com",
    "jobborse.ch",
    "jobs.ac.uk",
    "jobs.ch",
    "jobs.generalcatalyst.com",
    "jobsfuerniedersachsen.de",
    "jobstore.com",
    "jobvector.de",
    "jobware.de",
    "jobwelt.work",
    "jooble.org",
    "karriere.at",
    "kimeta.de",
    "kununu.com",
    "linkedin.com",
    "monster.de",
    "opportunita.org",
    "photonicsbw.de",
    "qarera.com",
    "remoterocketship.com",
    "simplyhired.com",
    "simplyhired.de",
    "stellenanzeigen.de",
    "stepstone.de",
    "studysmarter.de",
    "talendo.ch",
    "talent.com",
    "toproles.eu",
    "welcometothejungle.com",
    "wellfound.com",
    "workmundi.com",
    "xing.com",
    "ziprecruiter.com",
    "ziprecruiter.de",
]


def link_domain(url):
    return urlparse(url or "").netloc.lower().removeprefix("www.")


def is_job_board_url(url):
    domain = link_domain(url)
    return any(
        domain == board_domain or domain.endswith(f".{board_domain}")
        for board_domain in JOB_BOARD_DOMAINS
    )
