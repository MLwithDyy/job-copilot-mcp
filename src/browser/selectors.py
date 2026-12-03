JOBSTREET = {
    "card": "article[data-card-type='JobCard']",
    "title": "a[data-automation='jobTitle']",
    "company": "a[data-automation='jobCompany']",
    "details": "div[data-automation='jobAdDetails']",
    "location": "span[data-automation='job-detail-location']",
    "apply_btn": "a[data-automation='job-detail-apply'], button:has-text('Lamar'), button:has-text('Apply')",
    "write_cl_label": "label:has-text('Tulis surat lamaran'), label:has-text('Write a cover letter')",
}

GLINTS = {
    "job_link": "a[href*='/id/opportunities/jobs/']",
    "title": "h1",
    "company": "a[href*='/id/companies/']",
    "details": "main",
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