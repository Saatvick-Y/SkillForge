"""MCP tool behaviour, through a real MCP client. GitHub is simulated."""
import asyncio
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import installer
import offers
import skillforge as sf
from test_workflow import COMMIT, NEWER, FakeGitHub, PDF_ID, SITE

try:
    from mcp import Client, StdioServerParameters
    from mcp.types import ElicitResult

    import mcp_server
except ImportError:  # The Fetch worker image does not install the MCP SDK.
    mcp_server = None

TOOLS = {"discover_resources", "find_and_add", "confirm_add", "preview_install", "install_approved", "list_installed",
         "remove_installed", "create_handoff"}
MATCHES = {"status": "completed",
           "repositories": [{"resource_id": "repo:demo/skills", "stars": 100}],
           "skills": [{"resource_id": PDF_ID, "stars": 100}]}


@unittest.skipIf(mcp_server is None, "MCP SDK not installed (requirements-mcp.txt)")
class McpTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        sf.CACHE.clear()
        self.directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directory, True)
        self.github = FakeGitHub()
        patcher = patch.object(mcp_server, "client_session", self.github.client)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.server = mcp_server.create_server(self.directory)
        self.skill = Path(self.directory) / ".claude" / "skills" / "pdf" / "SKILL.md"

    async def install_with(self, answer, mode):
        asked = []

        async def reply(context, params):
            asked.append(params.message)
            return answer

        async with Client(self.server, elicitation_callback=reply, mode=mode) as client:
            preview = await client.call_tool("preview_install", {"resource_id": PDF_ID})
            plan_id = preview.structured_content["plan_id"]
            result = await client.call_tool("install_approved", {"plan_id": plan_id})
        return result, asked

    async def test_approval_argument_is_not_visible_to_the_model(self):
        async with Client(self.server) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
        self.assertEqual(set(tools), TOOLS)
        self.assertEqual(set(tools["install_approved"].input_schema["properties"]), {"plan_id"})
        self.assertEqual(set(tools["confirm_add"].input_schema["properties"]), {"offer_id"})
        for form in (mcp_server.Approval, mcp_server.AddDecision):
            self.assertLessEqual(set(form.model_json_schema()), {"type", "properties", "required", "$schema"})

    async def test_only_the_users_yes_installs(self):
        for mode in ("auto", "legacy"):
            for answer in (ElicitResult(action="decline"), ElicitResult(action="cancel"),
                           ElicitResult(action="accept", content={"approve": False})):
                installer.state_path(Path(self.directory), "approvals", "rejected.json").unlink(missing_ok=True)
                result, asked = await self.install_with(answer, mode)
                self.assertTrue(result.is_error, (mode, answer))
                self.assertIn("a" * 40, asked[0])
                self.assertFalse(self.skill.exists())

    async def test_approved_install_then_handoff_and_removal(self):
        for mode in ("auto", "legacy"):
            result, asked = await self.install_with(
                ElicitResult(action="accept", content={"approve": True}), mode)
            self.assertFalse(result.is_error, result.content)
            self.assertEqual(len(asked), 1)
            self.assertTrue(self.skill.exists())
            async with Client(self.server) as client:
                listed = await client.call_tool("list_installed", {})
                self.assertEqual(listed.structured_content["resources"][0]["status"], "intact")
                removed = await client.call_tool("remove_installed", {"resource_id": PDF_ID})
                self.assertFalse(removed.is_error)
            self.assertFalse(self.skill.exists())

    async def test_client_without_dialogs_cannot_install_on_its_own(self):
        async with Client(self.server) as client:
            preview = await client.call_tool("preview_install", {"resource_id": PDF_ID})
            result = await client.call_tool("install_approved",
                                            {"plan_id": preview.structured_content["plan_id"]})
        self.assertTrue(result.is_error)
        self.assertIn("approve", result.content[0].text)
        self.assertFalse(self.skill.exists())

    async def test_terminal_approval_allows_a_client_without_dialogs(self):
        async with Client(self.server) as client:
            preview = await client.call_tool("preview_install", {"resource_id": PDF_ID})
            plan_id = preview.structured_content["plan_id"]
            installer.approve_in_terminal(installer.project_root(self.directory), plan_id)
            result = await client.call_tool("install_approved", {"plan_id": plan_id})
        self.assertFalse(result.is_error, result.content)
        self.assertTrue(self.skill.exists())

    async def test_codex_installs_and_removes_only_the_approved_project_skill(self):
        root = installer.project_root(self.directory)
        server = mcp_server.create_server(root, skill_client="codex")
        target = root / ".agents" / "skills" / "pdf" / "SKILL.md"
        async with Client(server) as client:
            preview = (await client.call_tool("preview_install", {"resource_id": PDF_ID})).structured_content
            plan_id = preview["plan_id"]
            self.assertIn(".agents/skills/pdf/SKILL.md", preview["preview"])
            refused = await client.call_tool("install_approved", {"plan_id": plan_id})
            self.assertTrue(refused.is_error)
            self.assertFalse(target.exists())
            installer.approve_in_terminal(root, plan_id)
            installed = await client.call_tool("install_approved", {"plan_id": plan_id})
            self.assertFalse(installed.is_error, installed.content)
            self.assertTrue(target.is_file())
            self.assertFalse(self.skill.exists())
            removed = await client.call_tool("remove_installed", {"resource_id": PDF_ID})
            self.assertFalse(removed.is_error, removed.content)
            self.assertFalse(target.exists())

    async def test_codex_cannot_use_a_claude_install_plan(self):
        root = installer.project_root(self.directory)
        async with Client(self.server) as client:
            preview = await client.call_tool("preview_install", {"resource_id": PDF_ID})
        plan_id = preview.structured_content["plan_id"]
        installer.approve_in_terminal(root, plan_id)
        async with Client(mcp_server.create_server(root, skill_client="codex")) as client:
            result = await client.call_tool("install_approved", {"plan_id": plan_id})
        self.assertTrue(result.is_error)
        self.assertIn("Run preview_install again", result.content[0].text)
        self.assertFalse(self.skill.exists())

    async def test_popularity_offer_pulls_only_repo_and_remembers_skill_rejection(self):
        root = installer.project_root(self.directory)
        server = mcp_server.create_server(root, skill_client="codex")
        target = root / ".agents" / "skills" / "pdf" / "SKILL.md"
        repo = root / ".skillforge" / "references" / "demo__skills"
        found = {
            "status": "completed",
            "repositories": [{"resource_id": "repo:demo/less-popular", "stars": 1}, *MATCHES["repositories"]],
            "skills": [{"resource_id": "skill:demo/less-popular:SKILL.md", "stars": 1}, *MATCHES["skills"]],
        }
        prompts = []

        async def approve_repo(context, params):
            prompts.append(params.message)
            return ElicitResult(action="accept", content={"install_skill": False, "pull_repository": True})

        with patch.object(mcp_server.project, "discover", return_value=found):
            async with Client(server, elicitation_callback=approve_repo) as client:
                pending = await client.call_tool("find_and_add", {"task": SITE})
                offer = pending.structured_content
                self.assertEqual(offer["choices"]["repository"]["resource_id"], "repo:demo/skills")
                self.assertEqual(offer["choices"]["skill"]["resource_id"], PDF_ID)
                self.assertFalse(repo.exists())
                self.assertFalse(target.exists())
                self.github.commit = NEWER
                sf.CACHE.clear()
                applied = await client.call_tool("confirm_add", {"offer_id": offer["offer_id"]})
                self.assertFalse(applied.is_error, applied.content)
                self.assertEqual(applied.structured_content["added"][0]["commit"], COMMIT)
                self.assertEqual(applied.structured_content["rejected"], [PDF_ID])
                self.assertEqual(len(prompts), 1)
                self.assertIn("100 source repository stars", prompts[0])
                self.assertNotIn("less-popular", prompts[0])
                self.assertTrue((repo / "LICENSE").is_file())
                self.assertFalse(target.exists())
                replay = await client.call_tool("confirm_add", {"offer_id": offer["offer_id"]})
                self.assertTrue(replay.is_error)

        restarted = mcp_server.create_server(root, skill_client="codex")
        with patch.object(mcp_server.project, "discover", return_value=MATCHES):
            async with Client(restarted, elicitation_callback=approve_repo) as client:
                repeat = await client.call_tool("find_and_add", {"task": SITE})
                self.assertNotIn("offer_id", repeat.structured_content)
                old = await client.call_tool("preview_install", {"resource_id": PDF_ID})
                self.assertTrue(old.is_error)
        self.assertEqual(len(prompts), 1)

    async def test_offer_decline_remembers_both_and_cancel_remembers_neither(self):
        root = installer.project_root(self.directory)
        for action, expected in (("cancel", set()), ("decline", {PDF_ID, "repo:demo/skills"})):
            async def answer(context, params):
                return ElicitResult(action=action)

            server = mcp_server.create_server(root, skill_client="codex")
            with patch.object(mcp_server.project, "discover", return_value=MATCHES):
                async with Client(server, elicitation_callback=answer, mode="legacy") as client:
                    pending = await client.call_tool("find_and_add", {"task": SITE})
                    result = await client.call_tool("confirm_add", {"offer_id": pending.structured_content["offer_id"]})
                    self.assertFalse(result.is_error, result.content)
            self.assertEqual(offers.rejected_resources(root), expected)
            self.assertFalse((root / ".agents").exists())
            self.assertFalse((root / ".skillforge" / "references").exists())

    async def test_find_and_add_does_not_overwrite_a_skill_file(self):
        root = installer.project_root(self.directory)
        target = root / ".agents" / "skills" / "pdf" / "SKILL.md"
        target.parent.mkdir(parents=True)
        target.write_text("my own skill", encoding="utf-8")
        found = {"status": "completed", "repositories": [], "skills": [{"resource_id": PDF_ID}]}
        server = mcp_server.create_server(root, skill_client="codex")
        with patch.object(mcp_server.project, "discover", return_value=found):
            async with Client(server) as client:
                result = await client.call_tool("find_and_add", {"task": SITE, "kind": "skill"})
        self.assertNotIn("offer_id", result.structured_content)
        self.assertTrue(result.structured_content["unavailable"])
        self.assertEqual(target.read_text(encoding="utf-8"), "my own skill")

    def test_approval_command_refuses_piped_input(self):
        async def preview():
            async with Client(self.server) as client:
                return await client.call_tool("preview_install", {"resource_id": PDF_ID})

        plan_id = asyncio.run(preview()).structured_content["plan_id"]
        script = str(Path(__file__).with_name("mcp_server.py"))
        run = subprocess.run([sys.executable, script, "--project", self.directory, "approve", plan_id],
                             input="yes\n", capture_output=True, text=True, timeout=60)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("typed by a person", run.stderr)
        self.assertFalse((Path(self.directory) / ".skillforge" / "approvals" / plan_id).exists())

    def test_terminal_offer_decision_refuses_piped_input(self):
        async def preview():
            with patch.object(mcp_server.project, "discover", return_value=MATCHES):
                async with Client(self.server) as client:
                    return await client.call_tool("find_and_add", {"task": SITE})

        offer_id = asyncio.run(preview()).structured_content["offer_id"]
        script = Path(__file__).with_name("mcp_server.py")
        run = subprocess.run(
            [sys.executable, str(script), "--project", self.directory, "decide", offer_id],
            input="yes\nno\n", capture_output=True, text=True, timeout=60,
        )
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("typed by a person", run.stderr)
        self.assertFalse(self.skill.exists())

    async def test_discovery_and_handoff_output(self):
        async def fake_discover(prompt, constraints=None):
            return {"status": "completed", "latency_ms": 1, "text": "", "requirements": {"terms": ["react"]},
                    "repositories": [{"name": "demo/skills", "url": "u", "description": "d" * 500, "license": "MIT",
                                      "reasons": ["react"], "pushed": "2026-12-01T00:00:00Z", "stars": 5}],
                    "skills": []}

        with patch.object(sf, "discover", fake_discover):
            async with Client(self.server) as client:
                found = (await client.call_tool("discover_resources", {"task": SITE})).structured_content
                self.assertEqual(found["brief"]["build"], SITE)
                self.assertEqual(found["repositories"][0]["resource_id"], "repo:demo/skills")
                self.assertEqual(found["repositories"][0]["compatibility"], "unverified")
                self.assertEqual(len(found["repositories"][0]["description"]), 200)
                again = (await client.call_tool("discover_resources", {"refinement": "Only MIT"})).structured_content
                self.assertEqual(again["brief"]["required"]["licenses"], ["MIT"])
                self.assertIn("react", again["brief"]["required"]["frameworks"])
                handoff = await client.call_tool("create_handoff", {"repositories": ["repo:demo/skills"]})
        self.assertEqual(handoff.structured_content["repositories"][0]["commit"], "a" * 40)
        self.assertTrue((Path(self.directory) / ".skillforge" / "handoff.md").exists())

    async def test_server_starts_over_stdio(self):
        script = str(Path(__file__).with_name("mcp_server.py"))
        for skill_client in ("claude", "codex"):
            params = StdioServerParameters(
                command=sys.executable, args=[script, "--project", self.directory, "--client", skill_client]
            )
            async with Client(params) as client:
                self.assertEqual({t.name for t in (await client.list_tools()).tools}, TOOLS)


if __name__ == "__main__":
    unittest.main()
