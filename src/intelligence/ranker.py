import json
from datetime import datetime, timezone
from pathlib import Path
from sentence_transformers import SentenceTransformer, util

from src.storage.db import get_connection

PROFILE_PATH = Path("data/profile_facts.json")
EXAMPLE_PROFILE_PATH = Path("data/profile_facts.example.json")
MODEL_NAME = "intfloat/multilingual-e5-small"
_CACHED_MODEL: SentenceTransformer | None = None


def get_encoder() -> SentenceTransformer:
    global _CACHED_MODEL
    if _CACHED_MODEL is None:
        print(f"[Ranker] Memuat {MODEL_NAME} di CPU...")
        _CACHED_MODEL = SentenceTransformer(MODEL_NAME, device="cpu")
    return _CACHED_MODEL


def build_profile_query() -> str:
    path = PROFILE_PATH if PROFILE_PATH.exists() else EXAMPLE_PROFILE_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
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

    model = get_encoder()
    query_emb = model.encode(build_profile_query(), normalize_embeddings=True)
    passages = [
        f"passage: {r['title']} at {r['company']}. {(r['description'] or '')[:2500]}"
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


if __name__ == "__main__":
    rank_new_jobs()