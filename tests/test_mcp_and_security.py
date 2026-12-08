import subprocess
from pathlib import Path
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@pytest.mark.asyncio
async def test_mcp_stdio_tools_registered():
    server_params = StdioServerParameters(
        command="python",
        args=["-m", "src.server"],
    )
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools_result = await session.list_tools()
            tool_names = {t.name for t in tools_result.tools}

            expected_tools = {
                "scrape_jobs",
                "rank_jobs",
                "generate_application_kits",
                "list_jobs",
                "get_job_kit",
                "update_job_status",
            }
            assert expected_tools.issubset(tool_names)

            tools_by_name = {t.name: t for t in tools_result.tools}
            assert "platforms" in tools_by_name["scrape_jobs"].input_schema.get("properties", {})
            assert "platform" in tools_by_name["list_jobs"].input_schema.get("properties", {})


def test_sensitive_paths_ignored_by_git():
    gitignore = Path(".gitignore").read_text(encoding="utf-8")
    for sensitive_entry in [".env", "data/jobs.db", "data/browser_profile/", "data/profile_facts.json"]:
        assert sensitive_entry in gitignore