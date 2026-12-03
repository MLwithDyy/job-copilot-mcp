import json
from datetime import datetime, timezone
from fastmcp import FastMCP

from src.browser.prefill import open_and_prefill_job
from src.browser.scraper import run_scrape
from src.intelligence.agent import prepare_top_jobs
from src.intelligence.ranker import rank_new_jobs
from src.storage.db import get_connection, init_db

mcp = FastMCP("job-copilot-mcp")


@mcp.tool()
async def scrape_jobs(
    keywords: list[str] = ["AI Engineer", "Machine Learning Engineer"],
    max_per_source: int = 10,
) -> str:
    """Mengambil lowongan terbaru dari JobStreet dan Glints ke database SQLite lokal."""
    await run_scrape(keywords=keywords, max_per_source=max_per_source)
    return f"Scraping selesai untuk keywords: {keywords}."


@mcp.tool()
def rank_jobs() -> str:
    """Menilai seluruh lowongan baru menggunakan local CPU embedding (0 kuota API)."""
    count = rank_new_jobs()
    return f"Berhasil memberi skor semantik pada {count} lowongan baru."


@mcp.tool()
async def generate_application_kits(top_k: int = 3) -> str:
    """Membuat analisis kecocokan, cover letter, dan jawaban screening untuk top K lowongan."""
    await prepare_top_jobs(top_k=top_k)
    return f"Selesai menyiapkan draf lamaran untuk {top_k} lowongan teratas."


@mcp.tool()
def list_jobs(status: str = "PREPARED", limit: int = 10) -> str:
    """Melihat daftar lowongan berdasarkan status (NEW, RANKED, PREPARED, APPLIED, SKIPPED)."""
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, semantic_score, platform, title, company, location, status, url
            FROM jobs
            WHERE status = ?
            ORDER BY semantic_score DESC
            LIMIT ?
            """,
            (status.upper(), limit),
        ).fetchall()

    if not rows:
        return f"Tidak ada lowongan dengan status {status}."
    return json.dumps([dict(r) for r in rows], ensure_ascii=False, indent=2)


@mcp.tool()
def get_job_kit(job_id: int) -> str:
    """Membaca detail deskripsi, cover letter, dan jawaban screening untuk satu job_id."""
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not row:
        return f"Job ID {job_id} tidak ditemukan."
    return json.dumps(dict(row), ensure_ascii=False, indent=2)


@mcp.tool()
def update_job_status(job_id: int, status: str) -> str:
    """Mengubah status lowongan (APPLIED, SKIPPED, PREPARED)."""
    allowed = {"NEW", "RANKED", "PREPARED", "APPLIED", "SKIPPED"}
    status_upper = status.upper()
    if status_upper not in allowed:
        return f"Status tidak valid. Pilih salah satu: {allowed}"

    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute(
            "UPDATE jobs SET status = ?, updated_at = ? WHERE id = ?",
            (status_upper, now, job_id),
        )
    return f"Status Job ID {job_id} diperbarui menjadi {status_upper}."


if __name__ == "__main__":
    init_db()
    mcp.run()