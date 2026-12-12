import asyncio
import base64
import hashlib
import hmac
import json
import os
import unittest
from unittest.mock import patch

import httpx
import skillforge as sf
import agent
import fetch_users_ping as telemetry


class DiscoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        sf.CACHE.clear()

    async def test_routing_address_is_not_sent_as_a_search_term(self):
        address = "agent1qg66rm5xmwr9emtpqfflz8z96umm25n266kxle39p6gehm0457z92rvup5h"
        queries = []

        def route(request):
            query = request.url.params.get("q")
            if query:
                queries.append(query)
            return httpx.Response(200, json={"items": []})

        client = httpx.AsyncClient(transport=httpx.MockTransport(route))
        with patch.object(sf.httpx, "AsyncClient", return_value=client):
            result = await sf.discover(f"**@{address}** so i want to build an website for ecommerce")

        self.assertIn("website ecommerce archived:false", queries)
        self.assertTrue(all(address not in query for query in queries))
        self.assertIn("**Looking for** website, ecommerce", result["text"])
        self.assertEqual(sf.requirements(address)["terms"], [])

    async def test_live_pipeline_with_controlled_metadata(self):
        source = {"name":"pdf","full_name":"demo/pdf","html_url":"https://github.com/demo/pdf",
                  "description":"PDF extraction offline","license":{"spdx_id":"MIT"},"language":"Python",
                  "default_branch":"main","pushed_at":"2026-12-10T00:00:00Z"}
        doc = "---\nname: pdf\ndescription: Extract tables from PDFs offline\nlicense: MIT\n---\nReview locally"
        def route(req):
            p = req.url.path
            if p.endswith("search/repositories"):
                data = {"items":[source]}
            elif "/git/trees/" in p:
                data = {"tree":[{"type":"blob","path":"pdf/SKILL.md","sha":"abc"},
                                {"type":"blob","path":"pdf/NOT-SKILL.md","sha":"bad"}]}
            elif p.endswith("/git/blobs/abc"):
                data = {"content":base64.b64encode(doc.encode()).decode()}
            else:
                data = source
            return httpx.Response(200,json=data)
        transport = httpx.MockTransport(route)
        cls = httpx.AsyncClient
        with patch.object(sf.httpx,"AsyncClient",side_effect=lambda **kw:cls(transport=transport,**kw)):
            result = await sf.discover("Python PDF extraction offline, MIT only")
            cached = await sf.discover("Python PDF extraction offline, MIT only")
        self.assertEqual(result["status"],"completed")
        self.assertEqual(result["repositories"][0]["license"],"MIT")
        self.assertTrue(all(s["path"]=="pdf/SKILL.md" and s["name"]=="pdf" for s in result["skills"]))
        self.assertEqual(cached["network_requests"],0)
        self.assertGreater(cached["cache_hits"],0)

    async def test_service_failure_and_empty_task(self):
        cls = httpx.AsyncClient
        transport = httpx.MockTransport(lambda r:httpx.Response(429))
        with patch.object(sf.httpx,"AsyncClient",side_effect=lambda **kw:cls(transport=transport,**kw)):
            result = await sf.discover("PDF extraction")
        self.assertEqual(result["status"],"source_error")
        self.assertIn("HTTP 429",result["text"])
        self.assertEqual((await sf.discover("find me a repo"))["status"],"needs_task")

    async def test_official_project_hash(self):
        with patch.dict(os.environ, MS_PROJECT_ID="esslope", MS_INGEST_KEY="local-test-key"), patch("urllib.request.urlopen") as http:
            telemetry._post_ping("local-test-only")
        req = http.call_args.args[0]
        expect = hmac.new(b"local-test-key",b"esslope:fetch:local-test-only",hashlib.sha256).hexdigest()
        self.assertEqual(json.loads(req.data),dict(project_id="esslope",channel="fetch",hashed_person_id="u_"+expect[:24]))
        self.assertNotIn(b"local-test-only",req.data)

    async def test_unfilled_template_skills_are_not_recommended(self):
        source = {"name":"pdf","full_name":"demo/pdf","html_url":"u","default_branch":"main","description":"pdf"}
        doc = "---\nname: pdf\ndescription: PDF extraction\n---\n*(Yours to write. Prompts below.)*\nFill this in.\n"
        def route(req):
            if "/git/trees/" in req.url.path:
                return httpx.Response(200,json={"tree":[{"type":"blob","path":"pdf/SKILL.md","sha":"abc"}]})
            if "/git/blobs/" in req.url.path:
                return httpx.Response(200,json={"content":base64.b64encode(doc.encode()).decode()})
            return httpx.Response(200,json={"items":[source]} if "search" in req.url.path else source)
        cls = httpx.AsyncClient
        transport = httpx.MockTransport(route)
        with patch.object(sf.httpx,"AsyncClient",side_effect=lambda **kw:cls(transport=transport,**kw)):
            result = await sf.discover("PDF extraction")
        self.assertEqual(result["skills"],[])

    async def test_many_followups_keep_the_original_task(self):
        seen = []
        async def fake(prompt, constraints=None):
            seen.append(prompt)
            return {"text": "ok", "status": "completed"}
        agent.reset_history()
        with patch.object(agent,"discover",fake):
            for text in ("PDF table extraction","Only MIT","prefer Python","must work offline","also Linux"):
                await agent.handle_user_query(text,sender="many",track_usage=False)
        self.assertTrue(seen[-1].startswith("PDF table extraction Only MIT prefer Python"))

    async def test_followup_preserves_task(self):
        with patch.object(agent,"discover") as worker:
            await agent.run_specialist_task("Only MIT",history=[{"role":"user","content":"PDF extraction"}])
        worker.assert_awaited_once_with("PDF extraction Only MIT")

