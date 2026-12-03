import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path("data/jobs.db")


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content_hash TEXT UNIQUE NOT NULL,
                platform TEXT NOT NULL,
                external_id TEXT,
                title TEXT NOT NULL,
                company TEXT NOT NULL,
                location TEXT,
                url TEXT NOT NULL,
                description TEXT NOT NULL,
                semantic_score REAL DEFAULT 0.0,
                llm_summary TEXT,
                cover_letter TEXT,
                screening_qa TEXT,
                status TEXT DEFAULT 'NEW', -- NEW, RANKED, PREPARED, APPLIED, SKIPPED
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_score ON jobs(semantic_score DESC)")


def compute_job_hash(company: str, title: str, description: str) -> str:
    normalized = f"{company.strip().lower()}|{title.strip().lower()}|{description.strip()[:500].lower()}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def upsert_job(
    platform: str,
    title: str,
    company: str,
    url: str,
    description: str,
    location: str = "",
    external_id: str = "",
) -> tuple[int, bool]:
    """Menyimpan lowongan baru. Mengembalikan (job_id, is_new)."""
    content_hash = compute_job_hash(company, title, description)
    now = datetime.now(timezone.utc).isoformat()

    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM jobs WHERE content_hash = ?", (content_hash,)
        ).fetchone()
        if existing:
            return existing["id"], False

        cursor = conn.execute(
            """
            INSERT INTO jobs (
                content_hash, platform, external_id, title, company,
                location, url, description, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                content_hash, platform, external_id, title.strip(),
                company.strip(), location.strip(), url.strip(),
                description.strip(), now, now,
            ),
        )
        return cursor.lastrowid, True


if __name__ == "__main__":
    init_db()
    job_id, created = upsert_job(
        platform="jobstreet",
        title="Junior AI / Machine Learning Engineer",
        company="PT Contoh Teknologi",
        location="Jakarta (Remote)",
        url="https://id.jobstreet.com/job/12345",
        description="Mencari AI Engineer menguasai Python, PyTorch, RAG, dan FastAPI.",
    )
    print(f"DB siap. Sample job_id={job_id}, is_new={created}")