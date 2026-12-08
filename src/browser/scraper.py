import asyncio
import html
import json
import random
import re
from pathlib import Path
from urllib.parse import quote_plus
from playwright.async_api import Page, Playwright, async_playwright

from src.browser.selectors import (
    EXCLUDED_TITLE_PATTERNS,
    GLINTS,
    JOBSTREET,
    KALIBRR,
    LINKEDIN_GUEST,
)
from src.browser.session import get_browser_context
from src.storage.db import init_db, upsert_job

PROFILE_PATH = Path("data/profile_facts.json")

GUEST_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def is_entry_or_mid_friendly(title: str) -> bool:
    return not any(
        re.search(pat, title, flags=re.IGNORECASE) for pat in EXCLUDED_TITLE_PATTERNS
    )


def load_target_keywords(fallback: list[str] | None = None) -> list[str]:
    if PROFILE_PATH.exists():
        data = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
        roles = data.get("target_roles", [])
        if roles:
            return roles[:4]
    return fallback or ["AI Engineer", "Machine Learning Engineer"]


async def human_delay(min_sec: float = 1.2, max_sec: float = 2.8) -> None:
    await asyncio.sleep(random.uniform(min_sec, max_sec))


def _extract_linkedin_job_id(urn: str, href: str) -> str:
    if urn and ":" in urn:
        candidate = urn.rsplit(":", 1)[-1].strip()
        if candidate.isdigit():
            return candidate
    match = re.search(r"(?:-|/)(\d{8,})(?:\?|$)", href)
    return match.group(1) if match else ""


async def scrape_linkedin_guest(
    playwright: Playwright, keyword: str, max_jobs: int = 15
) -> int:
    print(f"[LinkedIn Guest] Mencari '{keyword}' di Indonesia ...")
    browser = await playwright.chromium.launch(headless=True)
    guest_ctx = await browser.new_context(
        locale="id-ID",
        user_agent=GUEST_USER_AGENT,
    )
    page = await guest_ctx.new_page()
    new_count = 0

    try:
        resp = await guest_ctx.request.get(
            LINKEDIN_GUEST["search_url"],
            params={"keywords": keyword, "location": "Indonesia", "start": 0},
            timeout=20000,
        )
        if not resp.ok:
            print(f"  [!] LinkedIn search HTTP {resp.status}")
            return 0

        await page.set_content(await resp.text(), wait_until="domcontentloaded")
        cards = page.locator(LINKEDIN_GUEST["card"])
        count = min(await cards.count(), max_jobs)

        candidates: list[dict[str, str]] = []
        for i in range(count):
            card = cards.nth(i)
            title_el = card.locator(LINKEDIN_GUEST["title"]).first
            if await title_el.count() == 0:
                continue

            title = (await title_el.inner_text()).strip()
            if not is_entry_or_mid_friendly(title):
                print(f"  [-] Skip senior role: {title}")
                continue

            company_el = card.locator(LINKEDIN_GUEST["company"]).first
            company = (
                (await company_el.inner_text()).strip()
                if await company_el.count() > 0
                else "Unknown"
            )

            loc_el = card.locator(LINKEDIN_GUEST["location"]).first
            location = (
                (await loc_el.inner_text()).strip()
                if await loc_el.count() > 0
                else "Indonesia"
            )

            link_el = card.locator(LINKEDIN_GUEST["link"]).first
            href = (await link_el.get_attribute("href") or "").split("?")[0]
            urn = await card.get_attribute("data-entity-urn") or ""
            job_id = _extract_linkedin_job_id(urn, href)
            if not job_id:
                continue

            clean_url = f"https://www.linkedin.com/jobs/view/{job_id}/"
            candidates.append(
                {
                    "job_id": job_id,
                    "title": title,
                    "company": company,
                    "location": location,
                    "url": clean_url,
                }
            )

        for item in candidates:
            try:
                await human_delay(1.8, 3.2)
                detail_url = LINKEDIN_GUEST["detail_url"].format(job_id=item["job_id"])
                detail_resp = await guest_ctx.request.get(detail_url, timeout=20000)
                if not detail_resp.ok:
                    print(f"  [!] Skip {item['job_id']}: HTTP {detail_resp.status}")
                    continue

                await page.set_content(
                    await detail_resp.text(), wait_until="domcontentloaded"
                )
                desc_el = page.locator(LINKEDIN_GUEST["description"]).first
                description = (
                    (await desc_el.inner_text()).strip()
                    if await desc_el.count() > 0
                    else ""
                )
                if not description:
                    continue

                _, is_new = upsert_job(
                    platform="linkedin",
                    external_id=item["job_id"],
                    title=item["title"],
                    company=item["company"],
                    url=item["url"],
                    description=description,
                    location=item["location"],
                )
                if is_new:
                    new_count += 1
                    print(f"  [+] Baru: {item['title']} — {item['company']}")
            except Exception as e:
                print(f"  [!] Skip {item['job_id']}: {e}")
    finally:
        await guest_ctx.close()
        await browser.close()

    return new_count


async def scrape_jobstreet(page: Page, keyword: str, max_jobs: int = 15) -> int:
    slug = keyword.lower().replace(" ", "-")
    url = f"https://id.jobstreet.com/id/{slug}-jobs"
    print(f"[JobStreet] Membuka {url} ...")
    await page.goto(url, wait_until="domcontentloaded")
    await human_delay(2.5, 4.0)

    cards = page.locator(JOBSTREET["card"])
    count = min(await cards.count(), max_jobs)
    new_count = 0

    for i in range(count):
        try:
            card = cards.nth(i)
            title_el = card.locator(JOBSTREET["title"]).first
            company_el = card.locator(JOBSTREET["company"]).first

            title = (await title_el.inner_text()).strip()
            if not is_entry_or_mid_friendly(title):
                print(f"  [-] Skip senior role: {title}")
                continue

            company = (
                (await company_el.inner_text()).strip()
                if await company_el.count() > 0
                else "Unknown"
            )
            href = await title_el.get_attribute("href") or ""
            job_url = (
                f"https://id.jobstreet.com{href.split('?')[0]}"
                if href.startswith("/")
                else href
            )

            await title_el.click()
            await human_delay(1.5, 2.5)

            desc_el = page.locator(JOBSTREET["details"]).first
            description = await desc_el.inner_text() if await desc_el.count() > 0 else ""

            loc_el = page.locator(JOBSTREET["location"]).first
            location = (
                await loc_el.inner_text() if await loc_el.count() > 0 else "Indonesia"
            )

            if description:
                _, is_new = upsert_job(
                    platform="jobstreet",
                    title=title,
                    company=company,
                    url=job_url,
                    description=description,
                    location=location,
                )
                if is_new:
                    new_count += 1
                    print(f"  [+] Baru: {title} — {company}")
        except Exception as e:
            print(f"  [!] Skip card {i}: {e}")

    return new_count


async def scrape_glints(page: Page, keyword: str, max_jobs: int = 15) -> int:
    url = (
        f"https://glints.com/id/opportunities/jobs/explore?"
        f"keyword={quote_plus(keyword)}&country=ID&locationName=All+Cities%2FProvinces"
    )
    print(f"[Glints] Membuka {url} ...")
    await page.goto(url, wait_until="domcontentloaded")
    await human_delay(3.0, 4.5)

    links = page.locator(GLINTS["job_link"])
    seen_urls: list[str] = []
    total_links = await links.count()

    for i in range(total_links):
        href = await links.nth(i).get_attribute("href")
        if href and "/explore" not in href:
            full_url = (
                f"https://glints.com{href.split('?')[0]}"
                if href.startswith("/")
                else href.split("?")[0]
            )
            if full_url not in seen_urls:
                seen_urls.append(full_url)
        if len(seen_urls) >= max_jobs:
            break

    new_count = 0
    for job_url in seen_urls:
        try:
            await page.goto(job_url, wait_until="domcontentloaded")
            await human_delay(2.0, 3.5)

            title = (await page.locator(GLINTS["title"]).first.inner_text()).strip()
            if not is_entry_or_mid_friendly(title):
                print(f"  [-] Skip senior role: {title}")
                continue

            company_el = page.locator(GLINTS["company"]).first
            company = (
                (await company_el.inner_text()).strip()
                if await company_el.count() > 0
                else "Unknown"
            )
            description = await page.locator(GLINTS["details"]).first.inner_text()

            _, is_new = upsert_job(
                platform="glints",
                title=title,
                company=company,
                url=job_url,
                description=description,
                location="Indonesia",
            )
            if is_new:
                new_count += 1
                print(f"  [+] Baru: {title} — {company}")
        except Exception as e:
            print(f"  [!] Skip {job_url}: {e}")

    return new_count

def _clean_html_text(raw_html: str) -> str:
    text = html.unescape(raw_html or "")
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</p>|</li>|</div>|</h[1-6]>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def _parse_kalibrr_ld_json(raw_scripts: list[str]) -> dict[str, str]:
    for raw in raw_scripts:
        try:
            payload = json.loads(raw)
        except Exception:
            continue

        candidates = payload if isinstance(payload, list) else [payload]
        if isinstance(payload, dict) and isinstance(payload.get("@graph"), list):
            candidates.extend(payload["@graph"])

        for item in candidates:
            if not isinstance(item, dict) or item.get("@type") != "JobPosting":
                continue

            org = item.get("hiringOrganization")
            company = (
                org.get("name", "").strip()
                if isinstance(org, dict)
                else (org.strip() if isinstance(org, str) else "")
            )

            loc = item.get("jobLocation")
            if isinstance(loc, list) and loc:
                loc = loc[0]
            location = "Indonesia"
            if isinstance(loc, dict):
                addr = loc.get("address", {})
                if isinstance(addr, dict):
                    parts = [
                        addr.get("addressLocality", "").strip(),
                        addr.get("addressRegion", "").strip(),
                    ]
                    joined = ", ".join(p for p in parts if p)
                    if joined:
                        location = joined

            identifier = item.get("identifier")
            external_id = (
                str(identifier.get("value", "")).strip()
                if isinstance(identifier, dict)
                else ""
            )

            return {
                "title": str(item.get("title", "")).strip(),
                "company": company,
                "location": location,
                "description": _clean_html_text(str(item.get("description", ""))),
                "external_id": external_id,
            }
    return {}


async def scrape_kalibrr(page: Page, keyword: str, max_jobs: int = 15) -> int:
    slug = quote_plus(keyword.lower().replace(" ", "-"))
    url = KALIBRR["search_url"].format(slug=slug)
    print(f"[Kalibrr] Membuka {url} ...")
    await page.goto(url, wait_until="domcontentloaded")
    await human_delay(2.5, 4.0)

    links = page.locator(KALIBRR["job_link"])
    seen_urls: list[str] = []
    total_links = await links.count()

    for i in range(total_links):
        href = await links.nth(i).get_attribute("href")
        if href:
            full_url = (
                f"https://www.kalibrr.com{href.split('?')[0]}"
                if href.startswith("/")
                else href.split("?")[0]
            )
            if full_url not in seen_urls:
                seen_urls.append(full_url)
        if len(seen_urls) >= max_jobs:
            break

    new_count = 0
    for job_url in seen_urls:
        try:
            await page.goto(job_url, wait_until="domcontentloaded")
            await human_delay(2.0, 3.5)

            raw_scripts = await page.eval_on_selector_all(
                KALIBRR["ld_json"],
                "els => els.map(e => e.textContent || '')",
            )
            parsed = _parse_kalibrr_ld_json(raw_scripts)

            title = parsed.get("title") or (
                (await page.locator(KALIBRR["title"]).first.inner_text()).strip()
                if await page.locator(KALIBRR["title"]).count() > 0
                else ""
            )
            if not title:
                continue

            if not is_entry_or_mid_friendly(title):
                print(f"  [-] Skip senior role: {title}")
                continue

            company = parsed.get("company", "").strip()
            if not company:
                comp_el = page.locator(KALIBRR["company"]).first
                if await comp_el.count() > 0:
                    company = (await comp_el.inner_text()).strip()
            if not company:
                slug_match = re.search(r"/c/([^/]+)/jobs/", job_url)
                company = (
                    slug_match.group(1).replace("-", " ").title()
                    if slug_match
                    else "Unknown"
                )

            description = parsed.get("description")
            if not description:
                det_el = page.locator(KALIBRR["details"]).first
                description = (
                    (await det_el.inner_text()).strip()
                    if await det_el.count() > 0
                    else ""
                )

            id_match = re.search(r"/jobs/(\d+)", job_url)
            external_id = parsed.get("external_id") or (
                id_match.group(1) if id_match else ""
            )

            if description:
                _, is_new = upsert_job(
                    platform="kalibrr",
                    external_id=external_id,
                    title=title,
                    company=company,
                    url=job_url,
                    description=description,
                    location=parsed.get("location") or "Indonesia",
                )
                if is_new:
                    new_count += 1
                    print(f"  [+] Baru: {title} — {company}")
        except Exception as e:
            print(f"  [!] Skip {job_url}: {e}")

    return new_count

SUPPORTED_PLATFORMS = ("jobstreet", "glints", "linkedin", "kalibrr")


async def run_scrape(
    keywords: list[str] | None = None,
    max_per_source: int = 10,
    platforms: list[str] | None = None,
) -> int:
    init_db()
    target_keywords = keywords or load_target_keywords()
    selected = (
        {p.strip().lower() for p in platforms if p.strip()}
        if platforms
        else set(SUPPORTED_PLATFORMS)
    )
    unknown = selected - set(SUPPORTED_PLATFORMS)
    if unknown:
        raise ValueError(
            f"Platform tidak dikenal: {sorted(unknown)}. "
            f"Pilihan valid: {list(SUPPORTED_PLATFORMS)}"
        )

    total_new = 0
    async with async_playwright() as p:
        needs_persistent = bool(selected & {"jobstreet", "glints"})
        context = (
            await get_browser_context(p, headless=False)
            if needs_persistent
            else await p.chromium.launch(headless=True)
        )
        page = (
            (context.pages[0] if context.pages else await context.new_page())
            if needs_persistent
            else await context.new_page(locale="id-ID")
        )

        try:
            for kw in target_keywords:
                if "jobstreet" in selected:
                    total_new += await scrape_jobstreet(
                        page, kw, max_jobs=max_per_source
                    )
                if "glints" in selected:
                    total_new += await scrape_glints(
                        page, kw, max_jobs=max_per_source
                    )
                if "linkedin" in selected:
                    total_new += await scrape_linkedin_guest(
                        p, kw, max_jobs=max_per_source
                    )
                if "kalibrr" in selected:
                    total_new += await scrape_kalibrr(
                        page, kw, max_jobs=max_per_source
                    )
        finally:
            await context.close()

    print(f"\nSelesai! Total {total_new} lowongan baru tersimpan ke data/jobs.db.")
    return total_new


if __name__ == "__main__":
    asyncio.run(run_scrape(max_per_source=10))