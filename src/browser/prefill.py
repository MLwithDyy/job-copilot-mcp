import asyncio
from datetime import datetime, timezone
from playwright.async_api import Page, async_playwright

from src.browser.selectors import JOBSTREET
from src.browser.session import get_browser_context
from src.storage.db import get_connection


def _copy_to_clipboard(text: str) -> bool:
    if not text:
        return False
    try:
        import tkinter as tk

        root = tk.Tk()
        root.withdraw()
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update()
        root.destroy()
        return True
    except Exception:
        return False


async def _prefill_jobstreet(page: Page, cover_letter: str) -> None:
    apply_btn = page.locator(JOBSTREET["apply_btn"]).first
    if await apply_btn.count() > 0:
        try:
            await apply_btn.click()
            await asyncio.sleep(2.5)
        except Exception:
            pass

    write_cl_option = page.locator(JOBSTREET["write_cl_label"]).first
    if await write_cl_option.count() > 0:
        try:
            await write_cl_option.click()
            await asyncio.sleep(1.0)
        except Exception:
            pass

    textareas = page.locator("textarea:visible")
    if cover_letter and await textareas.count() > 0:
        try:
            await textareas.first.fill(cover_letter)
            print("[Prefill:JobStreet] Cover letter otomatis diisikan ke kolom surat lamaran.")
        except Exception as e:
            print(f"[Prefill:JobStreet] Gagal mengisi otomatis, silakan copy-paste dari terminal: {e}")


async def _prepare_manual_platform(platform: str, page: Page, cover_letter: str) -> None:
    copied = await asyncio.to_thread(_copy_to_clipboard, cover_letter)
    clipboard_note = (
        "Cover letter sudah disalin ke clipboard (tinggal Ctrl+V)."
        if copied
        else "Silakan salin cover letter dari output terminal di atas."
    )

    if platform == "linkedin":
        print(
            "[HITL:LinkedIn] Lowongan dibuka di browser. "
            "Jika belum login atau tombol mengarah ke ATS eksternal, lanjutkan manual di tab aktif. "
            + clipboard_note
        )
    elif platform == "kalibrr":
        print(
            "[HITL:Kalibrr] Halaman lowongan Kalibrr dibuka di browser. "
            "Klik Apply / Lamar dan unggah/tempel berkas secara manual. "
            + clipboard_note
        )
    elif platform == "glints":
        print(
            "[HITL:Glints] Halaman lowongan Glints dibuka di browser. "
            "Klik Lamar Cepat / Apply dan tempel cover letter secara manual. "
            + clipboard_note
        )
    else:
        print(
            f"[HITL:{platform}] Halaman lowongan dibuka untuk review manual. "
            + clipboard_note
        )


async def open_and_prefill_job(job_id: int) -> str:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()

    if not row:
        return f"Job ID {job_id} tidak ditemukan di database."

    job = dict(row)
    platform = (job.get("platform") or "unknown").strip().lower()
    cover_letter = job.get("cover_letter") or ""

    print(
        f"\n=== REVIEW LAMARAN [{platform.upper()}]: "
        f"[{job['id']}] {job['title']} — {job['company']} ==="
    )
    print(f"URL: {job['url']}")
    print(f"\n--- RINGKASAN KECOCOKAN ---\n{job.get('llm_summary') or '-'}")
    print(f"\n--- COVER LETTER (SIAP PASTE) ---\n{cover_letter or '-'}")
    print(f"\n--- JAWABAN SCREENING ---\n{job.get('screening_qa') or '-'}\n")

    async with async_playwright() as p:
        context = await get_browser_context(p, headless=False)
        try:
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(job["url"], wait_until="domcontentloaded")
            await asyncio.sleep(2.5)

            if platform == "jobstreet":
                await _prefill_jobstreet(page, cover_letter)
            else:
                await _prepare_manual_platform(platform, page, cover_letter)

            print("\n[HITL CHECKPOINT]")
            print("Silakan periksa form lamaran di browser dan klik SUBMIT secara manual.")
            status_input = await asyncio.to_thread(
                input,
                "Ketik 'y' jika sudah Submit (untuk tandai APPLIED), atau Enter untuk lewati: ",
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
            return msg
        finally:
            await context.close()


if __name__ == "__main__":
    import sys
    target_id = int(sys.argv[1]) if len(sys.argv) > 1 else 24
    print(asyncio.run(open_and_prefill_job(target_id)))