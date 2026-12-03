import asyncio
import sys
from pathlib import Path
from playwright.async_api import async_playwright, BrowserContext

PROFILE_DIR = Path("data/browser_profile")


async def get_browser_context(playwright, headless: bool = False) -> BrowserContext:
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    context = await playwright.chromium.launch_persistent_context(
        user_data_dir=str(PROFILE_DIR.resolve()),
        headless=headless,
        viewport={"width": 1366, "height": 768},
        locale="id-ID",
        timezone_id="Asia/Makassar",
        args=[
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
        ],
    )
    # Sembunyikan properti navigator.webdriver
    await context.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    )
    return context


async def manual_login_flow() -> None:
    """Buka browser agar user bisa login manual ke JobStreet & Glints sekali saja."""
    async with async_playwright() as p:
        context = await get_browser_context(p, headless=False)
        page1 = context.pages[0] if context.pages else await context.new_page()
        await page1.goto("https://id.jobstreet.com", wait_until="domcontentloaded")

        page2 = await context.new_page()
        await page2.goto("https://glints.com/id", wait_until="domcontentloaded")

        print("\n[ACTION REQUIRED]")
        print("1. Silakan login ke akun JobStreet dan Glints di jendela browser yang terbuka.")
        print("2. Pastikan CV terbaru kamu juga sudah terunggah di masing-masing profil.")
        print("3. Jika sudah selesai, kembali ke terminal ini dan tekan ENTER untuk menyimpan sesi...")
        await asyncio.to_thread(input)

        await context.close()
        print("Sesi berhasil disimpan di data/browser_profile!")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "login":
        asyncio.run(manual_login_flow())
    else:
        print("Gunakan: uv run python -m src.browser.session login")