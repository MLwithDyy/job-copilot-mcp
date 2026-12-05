import sqlite3
from unittest.mock import patch
from src.intelligence.agent import ApplicationKit
from src.storage import db


def test_compute_job_hash_deterministic():
    h1 = db.compute_job_hash("PT AI", "ML Engineer", "Build RAG pipelines")
    h2 = db.compute_job_hash(" pt ai ", "ML ENGINEER", "build rag pipelines")
    assert h1 == h2


def test_upsert_deduplication(tmp_path):
    temp_db = tmp_path / "test_jobs.db"
    with patch.object(db, "DB_PATH", temp_db):
        db.init_db()
        id1, is_new1 = db.upsert_job(
            platform="jobstreet",
            title="AI Engineer",
            company="Tech Corp",
            url="https://example.com/1",
            description="Python PyTorch MCP",
        )
        id2, is_new2 = db.upsert_job(
            platform="jobstreet",
            title="AI Engineer",
            company="Tech Corp",
            url="https://example.com/1",
            description="Python PyTorch MCP",
        )
        assert is_new1 is True
        assert is_new2 is False
        assert id1 == id2


def test_application_kit_schema():
    kit = ApplicationKit(
        match_reasoning="Cocok karena pengalaman MCP dan RAG.",
        key_requirements=["Python", "LLM", "FastAPI"],
        cover_letter="Halo tim rekrutmen, saya tertarik melamar posisi AI Engineer.",
        screening_answers={"expected_salary": "Negosiasi"},
    )
    assert len(kit.key_requirements) == 3

def test_ollama_fallback_without_openai_key(monkeypatch):
    from src.intelligence.agent import get_available_models

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    models = dict(get_available_models())
    assert "Ollama Local (qwen2.5:3b)" in models
