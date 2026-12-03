import json
from datetime import datetime, timezone
from pathlib import Path
from sentence_transformers import SentenceTransformer, util

from src.storage.db import get_connection

PROFILE_PATH = Path("data/profile_facts.json")
MODEL_NAME = "intfloat/multilingual-e5-small"


def build_profile_query() -> str:
    data = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    roles = ", ".join(data["target_roles"])
    skills = ", ".join(data["core_skills"])
    highlights = " ".join(data["key_highlights"])
    return (
        f"query: Target roles: {roles}. "
        f"Core technical skills: {skills}. "
        f"Background & achievements: {highlights}"
    )


def rank_new_jobs() -> int:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, title, company, description FROM jobs WHERE status = 'NEW'"
        ).fetchall()

    if not rows:
        print("[Ranker] Tidak ada lowongan berstatus NEW.")
        return 0

    print(f"[Ranker] Memuat {MODEL_NAME} di CPU untuk menilai {len(rows)} lowongan...")
    model = SentenceTransformer(MODEL_NAME, device="cpu")

    query_emb = model.encode(build_profile_query(), normalize_embeddings=True)
    passages = [
        f"passage: {r['title']} at {r['company']}. {r['description'][:2500]}"
        for r in rows
    ]
    doc_embs = model.encode(passages, normalize_embeddings=True, batch_size=16)

    scores = util.cos_sim(query_emb, doc_embs)[0].tolist()
    now = datetime.now(timezone.utc).isoformat()

    with get_connection() as conn:
        for row, score in zip(rows, scores):
            conn.execute(
                """
                UPDATE jobs
                SET semantic_score = ?, status = 'RANKED', updated_at = ?
                WHERE id = ?
                """,
                (round(float(score), 4), now, row["id"]),
            )

    print(f"[Ranker] Selesai menilai {len(rows)} lowongan.")
    return len(rows)


def show_top_jobs(limit: int = 10) -> None:
    with get_connection() as conn:
        top = conn.execute(
            """
            SELECT id, semantic_score, platform, title, company, status
            FROM jobs
            ORDER BY semantic_score DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    print(f"\n=== TOP {limit} LOWONGAN PALING RELEVAN ===")
    for r in top:
        print(f"[{r['id']}] Score: {r['semantic_score']:.4f} | ({r['platform']}) {r['title']} — {r['company']} [{r['status']}]")


if __name__ == "__main__":
    rank_new_jobs()
    show_top_jobs(10)