import hashlib
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path("data/jobs.db")

_VOLATILE_LINE_PATTERNS = (
    r"^online\s+(?:kemarin|hari ini|baru saja|yesterday|today|.*(?:lalu|ago))$",
    r"^diperbarui\s+.*(?:lalu|ago)$",
    r"^tayang\s+.*(?:lalu|ago)$",
    r"^rekruter terakhir aktif\s+.*$",
    r"^lowongan dipasang\s+.*$",
)


def normalize_url(url: str) -> str:
    clean = (url or "").strip().split("?")[0].split("#")[0].rstrip("/")
    return clean


def _strip_volatile_lines(text: str) -> str:
    lines = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        lowered = line.lower()
        if any(re.match(pat, lowered) for pat in _VOLATILE_LINE_PATTERNS):
            continue
        lines.append(line)
    return "\n".join(lines)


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
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_url ON jobs(url)")


def compute_job_hash(company: str, title: str, description: str) -> str:
    stable_desc = _strip_volatile_lines(description)
    normalized = f"{company.strip().lower()}|{title.strip().lower()}|{stable_desc[:500].lower()}"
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
    """Menyimpan lowongan baru dengan deduplikasi hash, URL kanonik, dan external_id."""
    clean_url = normalize_url(url)
    clean_company = company.strip() or "Unknown"
    clean_title = title.strip()
    clean_ext_id = (external_id or "").strip()
    content_hash = compute_job_hash(clean_company, clean_title, description)
    now = datetime.now(timezone.utc).isoformat()

    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id, company FROM jobs WHERE content_hash = ?", (content_hash,)
        ).fetchone()
        if not existing and clean_url:
            existing = conn.execute(
                "SELECT id, company FROM jobs WHERE rtrim(url, '/') = ?",
                (clean_url,),
            ).fetchone()
        if not existing and clean_ext_id:
            existing = conn.execute(
                "SELECT id, company FROM jobs WHERE platform = ? AND external_id = ?",
                (platform, clean_ext_id),
            ).fetchone()

        if existing:
            if (
                existing["company"] in ("Unknown", "", None)
                and clean_company not in ("Unknown", "")
            ):
                conn.execute(
                    "UPDATE jobs SET company = ?, updated_at = ? WHERE id = ?",
                    (clean_company, now, existing["id"]),
                )
            return existing["id"], False

        cursor = conn.execute(
            """
            INSERT INTO jobs (
                content_hash, platform, external_id, title, company,
                location, url, description, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                content_hash,
                platform,
                clean_ext_id,
                clean_title,
                clean_company,
                location.strip(),
                clean_url or url.strip(),
                description.strip(),
                now,
                now,
            ),
        )
        return cursor.lastrowid, True


_STATUS_PRIORITY = {
    "APPLIED": 5,
    "PREPARED": 4,
    "RANKED": 3,
    "NEW": 2,
    "SKIPPED": 1,
}


def deduplicate_and_repair_jobs() -> dict[str, int]:
    """Menghapus halaman non-lowongan, menggabungkan duplikat URL, dan merapikan nama company."""
    from src.browser.scraper import (
        _extract_kalibrr_company_from_text,
        normalize_company_name,
    )

    removed_junk = 0
    removed_dups = 0
    repaired_companies = 0

    with get_connection() as conn:
        junk_cur = conn.execute(
            """
            DELETE FROM jobs
            WHERE lower(url) LIKE '%/opportunities/jobs/recommended%'
               OR lower(title) LIKE '%direkomendasikan untuk kamu%'
            """
        )
        removed_junk = junk_cur.rowcount

        rows = conn.execute(
            """
            SELECT id, platform, title, company, url, description,
                   semantic_score, cover_letter, status
            FROM jobs
            """
        ).fetchall()

        groups: dict[str, list[sqlite3.Row]] = {}
        for row in rows:
            key = normalize_url(row["url"]) or f"id:{row['id']}"
            groups.setdefault(key, []).append(row)

        ids_to_delete: list[int] = []
        for canonical_url, group in groups.items():
            if len(group) > 1:
                group_sorted = sorted(
                    group,
                    key=lambda r: (
                        _STATUS_PRIORITY.get(r["status"], 0),
                        1 if (r["cover_letter"] or "").strip() else 0,
                        float(r["semantic_score"] or 0.0),
                        r["id"],
                    ),
                    reverse=True,
                )
                winner = group_sorted[0]
                for loser in group_sorted[1:]:
                    ids_to_delete.append(loser["id"])
                keep_row = winner
            else:
                keep_row = group[0]

            new_company = keep_row["company"]
            if keep_row["platform"] == "kalibrr":
                extracted = _extract_kalibrr_company_from_text(
                    keep_row["description"], keep_row["title"]
                )
                if extracted:
                    new_company = extracted
            elif keep_row["platform"] == "jobstreet" and new_company in (
                "Unknown",
                "",
                None,
            ):
                new_company = "Perusahaan Dirahasiakan"

            new_company = normalize_company_name(new_company)
            if new_company != keep_row["company"]:
                conn.execute(
                    "UPDATE jobs SET company = ? WHERE id = ?",
                    (new_company, keep_row["id"]),
                )
                repaired_companies += 1

        if ids_to_delete:
            placeholders = ",".join("?" for _ in ids_to_delete)
            dup_cur = conn.execute(
                f"DELETE FROM jobs WHERE id IN ({placeholders})", ids_to_delete
            )
            removed_dups = dup_cur.rowcount

    return {
        "removed_junk": removed_junk,
        "removed_dups": removed_dups,
        "repaired_companies": repaired_companies,
    }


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