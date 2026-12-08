import sqlite3
from unittest.mock import patch
import pytest
from src.intelligence.agent import ApplicationKit
from src.storage import db


def test_compute_job_hash_deterministic():
    h1 = db.compute_job_hash("PT AI", "ML Engineer", "Build RAG pipelines\nOnline kemarin")
    h2 = db.compute_job_hash(" pt ai ", "ML ENGINEER", "build rag pipelines\nOnline 3 jam yang lalu")
    assert h1 == h2


def test_upsert_deduplication(tmp_path):
    temp_db = tmp_path / "test_jobs.db"
    with patch.object(db, "DB_PATH", temp_db):
        db.init_db()
        id1, is_new1 = db.upsert_job(
            platform="glints",
            title="AI Engineer",
            company="Unknown",
            url="local://glints/jobs/ai-engineer/12345678-aaaa-bbbb-cccc-1234567890ab/",
            description="Python PyTorch MCP\nOnline kemarin",
        )
        id2, is_new2 = db.upsert_job(
            platform="glints",
            title="AI Engineer",
            company="PT Tech Corp",
            url="local://glints/jobs/ai-engineer/12345678-aaaa-bbbb-cccc-1234567890ab?utm_source=search",
            description="Different header text\nOnline 2 jam yang lalu",
        )
        assert is_new1 is True
        assert is_new2 is False
        assert id1 == id2
        with db.get_connection() as conn:
            row = conn.execute("SELECT company FROM jobs WHERE id = ?", (id1,)).fetchone()
            assert row["company"] == "PT Tech Corp"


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


def test_entry_or_mid_title_filter():
    from src.browser import scraper

    assert scraper.is_entry_or_mid_friendly("Junior AI Engineer") is True
    assert scraper.is_entry_or_mid_friendly("Machine Learning Engineer") is True
    assert scraper.is_entry_or_mid_friendly("Senior Machine Learning Engineer") is False
    assert scraper.is_entry_or_mid_friendly("Lead AI Engineer") is False
    assert scraper.is_entry_or_mid_friendly("Principal Data Scientist") is False


def test_extract_linkedin_job_id():
    from src.browser import scraper

    assert (
        scraper._extract_linkedin_job_id("urn:li:jobPosting:4482985280", "")
        == "4482985280"
    )
    assert (
        scraper._extract_linkedin_job_id(
            "", "/jobs/view/ai-engineer-4123456789?trk=test"
        )
        == "4123456789"
    )
    assert scraper._extract_linkedin_job_id("", "/jobs") == ""


def test_parse_kalibrr_ld_json():
    import json
    from src.browser import scraper

    ld_payload = json.dumps(
        {
            "@type": ["JobPosting"],
            "title": "AI & Automation Support Engineer",
            "hiringOrganization": {"@type": "Organization", "name": "ATI Business Group"},
            "jobLocation": {
                "@type": "Place",
                "address": {
                    "addressLocality": "Jakarta Selatan",
                    "addressRegion": "DKI Jakarta",
                },
            },
            "identifier": {"value": "256789"},
            "description": "<p>Build <b>AI workflows</b><br>and Python tools.</p>",
        }
    )
    parsed = scraper._parse_kalibrr_ld_json([ld_payload])
    assert parsed["title"] == "AI & Automation Support Engineer"
    assert parsed["company"] == "ATI Business Group"
    assert parsed["location"] == "Jakarta Selatan, DKI Jakarta"
    assert parsed["external_id"] == "256789"
    assert "Build AI workflows" in parsed["description"]
    assert "and Python tools." in parsed["description"]


def test_kalibrr_and_company_name_normalization():
    from src.browser import scraper

    desc = "Data Analyst Leader \u2022\nPT Pantja Artha Niaga\n\u2022\nJakarta Pusat, Indonesia"
    assert scraper._extract_kalibrr_company_from_text(desc, "Data Analyst Leader") == "PT Pantja Artha Niaga"
    assert scraper.normalize_company_name("Pt Satkomindo Mediyasa") == "PT Satkomindo Mediyasa"
    assert scraper._format_slug_company("pt-adicipta-inovasi-teknologi") == "PT Adicipta Inovasi Teknologi"


@pytest.mark.asyncio
async def test_run_scrape_rejects_unknown_platform():
    from src.browser import scraper

    with pytest.raises(ValueError, match="Platform tidak dikenal"):
        await scraper.run_scrape(
            keywords=["AI Engineer"],
            max_per_source=1,
            platforms=["unknown_board"],
        )


@pytest.mark.asyncio
async def test_run_scrape_headless_routing_for_guest_platforms():
    from unittest.mock import AsyncMock, MagicMock
    from src.browser import scraper

    mock_browser = MagicMock()
    mock_browser.new_page = AsyncMock(return_value=MagicMock())
    mock_browser.close = AsyncMock()

    mock_pw = MagicMock()
    mock_pw.chromium.launch = AsyncMock(return_value=mock_browser)

    mock_cm = MagicMock()
    mock_cm.__aenter__ = AsyncMock(return_value=mock_pw)
    mock_cm.__aexit__ = AsyncMock(return_value=None)

    with (
        patch.object(scraper, "init_db"),
        patch.object(scraper, "async_playwright", return_value=mock_cm),
        patch.object(scraper, "get_browser_context", new_callable=AsyncMock) as mock_ctx,
        patch.object(
            scraper, "scrape_linkedin_guest", new_callable=AsyncMock, return_value=2
        ) as mock_li,
        patch.object(
            scraper, "scrape_kalibrr", new_callable=AsyncMock, return_value=1
        ) as mock_kl,
    ):
        added = await scraper.run_scrape(
            keywords=["AI Engineer"],
            max_per_source=2,
            platforms=["linkedin", "kalibrr"],
        )

    assert added == 3
    mock_ctx.assert_not_called()
    mock_pw.chromium.launch.assert_awaited_once_with(headless=True)
    mock_li.assert_awaited_once()
    mock_kl.assert_awaited_once()


@pytest.mark.asyncio
async def test_open_and_prefill_platform_routing(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock, MagicMock
    from src.browser import prefill

    temp_db = tmp_path / "prefill_jobs.db"
    with (
        patch.object(db, "DB_PATH", temp_db),
        patch.object(prefill, "get_connection", db.get_connection),
    ):
        db.init_db()
        li_id, _ = db.upsert_job(
            platform="linkedin",
            title="ML Engineer",
            company="AME Research",
            url="local://jobs/view/105",
            description="PyTorch and RAG",
        )
        js_id, _ = db.upsert_job(
            platform="jobstreet",
            title="AI Engineer",
            company="PT AI",
            url="local://job/106",
            description="FastAPI and LLM",
        )
        with db.get_connection() as conn:
            conn.execute(
                "UPDATE jobs SET cover_letter = 'Halo tim rekrutmen' WHERE id IN (?, ?)",
                (li_id, js_id),
            )

        mock_page = MagicMock()
        mock_page.goto = AsyncMock()
        mock_context = MagicMock()
        mock_context.pages = [mock_page]
        mock_context.close = AsyncMock()

        mock_cm = MagicMock()
        mock_cm.__aenter__ = AsyncMock(return_value=MagicMock())
        mock_cm.__aexit__ = AsyncMock(return_value=None)

        monkeypatch.setattr("builtins.input", lambda _: "y")

        with (
            patch.object(prefill, "async_playwright", return_value=mock_cm),
            patch.object(
                prefill,
                "get_browser_context",
                new_callable=AsyncMock,
                return_value=mock_context,
            ),
            patch.object(
                prefill, "_prefill_jobstreet", new_callable=AsyncMock
            ) as mock_js_fill,
            patch.object(
                prefill, "_prepare_manual_platform", new_callable=AsyncMock
            ) as mock_manual,
        ):
            msg_li = await prefill.open_and_prefill_job(li_id)
            assert "APPLIED" in msg_li
            mock_manual.assert_awaited_once()
            mock_js_fill.assert_not_called()

            mock_manual.reset_mock()
            msg_js = await prefill.open_and_prefill_job(js_id)
            assert "APPLIED" in msg_js
            mock_js_fill.assert_awaited_once()
            mock_manual.assert_not_called()

        with db.get_connection() as conn:
            statuses = dict(conn.execute("SELECT id, status FROM jobs").fetchall())
            assert statuses[li_id] == "APPLIED"
            assert statuses[js_id] == "APPLIED"
