JOBSTREET = {
    "card": "article[data-card-type='JobCard']",
    "title": "a[data-automation='jobTitle']",
    "company": "a[data-automation='jobCompany'], span[data-automation='jobCompany'], [data-automation='advertiser-name']",
    "detail_company": "[data-automation='advertiser-name'], span[data-automation='jobCompany'], a[data-automation='jobCompany']",
    "details": "div[data-automation='jobAdDetails']",
    "location": "span[data-automation='job-detail-location']",
    "apply_btn": "a[data-automation='job-detail-apply'], button:has-text('Lamar'), button:has-text('Apply')",
    "write_cl_label": "label:has-text('Tulis surat lamaran'), label:has-text('Write a cover letter')",
}

GLINTS = {
    "job_link": "a[href*='/id/opportunities/jobs/']",
    "title": "h1",
    "company": "main a[href*='/id/companies/'], a[href*='/id/companies/']",
    "details": "main",
}

LINKEDIN_GUEST = {
    "search_url": "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search",
    "detail_url": "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}",
    "card": "div.base-card",
    "link": "a.base-card__full-link",
    "title": "h3.base-search-card__title",
    "company": "h4.base-search-card__subtitle",
    "location": "span.job-search-card__location",
    "description": "div.show-more-less-html__markup",
}

KALIBRR = {
    "search_url": "https://www.kalibrr.com/id-ID/job-board/te/{slug}/1",
    "job_link": "a[href*='/c/'][href*='/jobs/']",
    "ld_json": "script[type='application/ld+json']",
    "title": "h1",
    "company": "h2 a[href*='/c/'], [itemprop='hiringOrganization'] [itemprop='name'], main a[href*='/c/']:not([href*='/jobs/'])",
    "details": "div[itemprop='description'], main",
}

EXCLUDED_TITLE_PATTERNS = (
    r"\bsenior\b",
    r"\bsr\.?\b",
    r"\blead\b",
    r"\bprincipal\b",
    r"\bmanager\b",
    r"\bhead of\b",
    r"\bdirector\b",
    r"\bvp\b",
)