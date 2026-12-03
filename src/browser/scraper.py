import asyncio
import json
import random
import re
from pathlib import Path
from urllib.parse import quote_plus
from playwright.async_api import Page, async_playwright

from src.browser.selectors import EXCLUDED_TITLE_PATTERNS, GLINTS, JOBSTREET
from src.browser.session import get_browser_context
from src.storage.db import init_db, upsert_job

PROFILE_PATH = Path("data/profile_facts.json")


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


async def run_scrape(
    keywords: list[str] | None = None, max_per_source: int = 10
) -> None:
    init_db()
    target_keywords = keywords or load_target_keywords()

    async with async_playwright() as p:
        context = await get_browser_context(p, headless=False)
        page = context.pages[0] if context.pages else await context.new_page()

        total_new = 0
        for kw in target_keywords:
            total_new += await scrape_jobstreet(page, kw, max_jobs=max_per_source)
            total_new += await scrape_glints(page, kw, max_jobs=max_per_source)

        await context.close()
        print(f"\nSelesai! Total {total_new} lowongan baru tersimpan ke data/jobs.db.")


if __name__ == "__main__":
    asyncio.run(run_scrape(max_per_source=10))