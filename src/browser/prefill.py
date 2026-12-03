import asyncio
import json
from datetime import datetime, timezone
from playwright.async_api import async_playwright

from src.browser.session import get_browser_context
from src.storage.db import get_connection


async def open_and_prefill_job(job_id: int) -> str:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()

    if not row:
        return f"Job ID {job_id} tidak ditemukan di database."

    job = dict(row)
    print(f"\n=== REVIEW LAMARAN: [{job['id']}] {job['title']} — {job['company']} ===")
    print(f"URL: {job['url']}")
    print(f"\n--- RINGKASAN KECOCOKAN ---\n{job.get('llm_summary') or '-'}")
    print(f"\n--- COVER LETTER (SIAP PASTE) ---\n{job.get('cover_letter') or '-'}")
    print(f"\n--- JAWABAN SCREENING ---\n{job.get('screening_qa') or '-'}\n")

    async with async_playwright() as p:
        context = await get_browser_context(p, headless=False)
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(job["url"], wait_until="domcontentloaded")
        await asyncio.sleep(2.5)

        # Coba klik tombol Lamar / Apply awal (bukan tombol Submit akhir)
        apply_btn = page.locator(
            "a[data-automation='job-detail-apply'], button:has-text('Lamar'), button:has-text('Apply')"
        ).first
        if await apply_btn.count() > 0:
            try:
                await apply_btn.click()
                await asyncio.sleep(2.5)
            except Exception:
                pass

        # Klik opsi "Tulis surat lamaran" / "Write a cover letter" di JobStreet jika ada
        write_cl_option = page.locator(
            "label:has-text('Tulis surat lamaran'), label:has-text('Write a cover letter')"
        ).first
        if await write_cl_option.count() > 0:
            try:
                await write_cl_option.click()
                await asyncio.sleep(1.0)
            except Exception:
                pass

        # Isi textarea cover letter yang sudah muncul
        cover_letter = job.get("cover_letter") or ""
        textareas = page.locator("textarea:visible")
        if cover_letter and await textareas.count() > 0:
            try:
                await textareas.first.fill(cover_letter)
                print("[Prefill] Cover letter otomatis diisikan ke kolom surat lamaran.")
            except Exception as e:
                print(f"[Prefill] Gagal mengisi otomatis, silakan copy-paste dari terminal: {e}")

        print("\n[HITL CHECKPOINT]")
        print("Silakan periksa form lamaran di browser dan klik SUBMIT secara manual.")
        status_input = await asyncio.to_thread(
            input, "Ketik 'y' jika sudah Submit (untuk tandai APPLIED), atau Enter untuk lewati: "
        )

        if status_input.strip().lower() == "y":
            now = datetime.now(timezone.utc).isoformat()
            with get_connection() as conn:
                conn.execute(
                    "UPDATE jobs SET status = 'APPLIED', updated_at = ? WHERE id = ?",
                    (now, job_id),
                )
            msg = f"Job ID {job_id} ({job['title']}) ditandai sebagai APPLIED."
        else:
            msg = f"Job ID {job_id} dibiarkan pada status {job['status']}."

        await context.close()
        return msg


if __name__ == "__main__":
    import sys
    target_id = int(sys.argv[1]) if len(sys.argv) > 1 else 24
    print(asyncio.run(open_and_prefill_job(target_id)))