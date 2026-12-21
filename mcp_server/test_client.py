#!/usr/bin/env python3
"""
Standalone end-to-end MCP client smoke test against EduSim-Agent FastMCP Server (stdio).
Verifies Tools, Resources, and Prompts + Hybrid RAG + on-demand image retrieval.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run_smoke_test() -> None:
    repo_root = str(Path(__file__).resolve().parent.parent)
    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_server.server"],
        cwd=repo_root,
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # 1. List capabilities
            tools = await session.list_tools()
            prompts = await session.list_prompts()
            templates = await session.list_resource_templates()
            print("Tools:", [t.name for t in tools.tools])
            print("Prompts:", [p.name for p in prompts.prompts])
            print("Resource templates:", [rt.uriTemplate for rt in templates.resourceTemplates])

            # 2. Call list_scenarios
            sc_res = await session.call_tool("list_scenarios", {"difficulty": "Junior"})
            sc_data = json.loads(sc_res.content[0].text)
            print(f"\nlist_scenarios(Junior): {sc_data['count']} scenarios")

            # 3. Read resource curriculum://rubric/{scenario_id}
            rubric_res = await session.read_resource("curriculum://rubric/seed_caching_read_heavy_junior")
            rubric_data = json.loads(rubric_res.contents[0].text)
            print(
                f"curriculum://rubric/seed_caching_read_heavy_junior: "
                f"found={rubric_data['found']} | title={rubric_data['title']}"
            )

            # 4. Call Hybrid RAG search_knowledge_base
            search_res = await session.call_tool(
                "search_knowledge_base",
                {"query": "Global cache architecture with shared cache", "top_k": 3},
            )
            search_data = json.loads(search_res.content[0].text)
            print(f"\nsearch_knowledge_base hits: {search_data['count']}")
            first_img_id = None
            for item in search_data["results"]:
                print(
                    f"  - {item['chunk_id']} | topic={item['topic']} | "
                    f"rrf={item['scores']['rrf']} | cos={item['scores']['cosine_sim']} | "
                    f"fts_rank={item['scores']['fts_rank']} | images={len(item['images'])}"
                )
                if item["images"] and not first_img_id:
                    first_img_id = item["images"][0]["id"]

            # 5. Fetch full base64 image on demand
            if first_img_id:
                img_res = await session.call_tool("get_document_image", {"image_id": first_img_id})
                img_data = json.loads(img_res.content[0].text)
                print(
                    f"\nget_document_image({first_img_id}): "
                    f"found={img_data['found']} | alt={img_data.get('alt_text')} | "
                    f"size_bytes={img_data.get('size_bytes')} | "
                    f"prefix={str(img_data.get('data_uri', ''))[:32]}..."
                )

            # 6. Render prompts
            rp = await session.get_prompt(
                "roleplay_system_prompt",
                {"scenario_id": "seed_caching_read_heavy_junior", "target_level": "Junior"},
            )
            print(f"\nroleplay_system_prompt rendered ({len(rp.messages[0].content.text)} chars)")

            ev = await session.get_prompt(
                "evaluator_prompt",
                {
                    "scenario_id": "seed_caching_read_heavy_junior",
                    "transcript": "Candidate: I would use Cache-Aside with Redis, 5-min TTL, and LRU eviction.",
                },
            )
            print(f"evaluator_prompt rendered ({len(ev.messages[0].content.text)} chars)")

            # 7. Read learner profile (non-existent dummy UUID check)
            lp = await session.read_resource("learner://profile/00000000-0000-0000-0000-000000000000")
            lp_data = json.loads(lp.contents[0].text)
            print(f"\nlearner://profile (missing UUID check): found={lp_data['found']}")

            print("\nMCP Server smoke test PASSED!")


if __name__ == "__main__":
    asyncio.run(run_smoke_test())
