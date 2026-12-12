import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from codex_bridge import AsiCodexBridge, CodexApp


class AsiBridgeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.codex = AsyncMock()
        self.codex.reply.return_value = "Codex's answer"
        self.bridge = AsiCodexBridge(self.codex)
        self.send = AsyncMock()

    async def connect(self):
        with patch("codex_bridge.yes_no", new_callable=AsyncMock, return_value=True) as approve:
            result = await self.bridge.handle("owner", "room", "Codex: Hello", self.send, "connect-1")
            self.assertIn("Windows confirmation", result)
            self.codex.reply.assert_not_awaited()
            await asyncio.wait_for(self.bridge.connection, 1)
            self.assertIn("Hello", approve.await_args.args[0])
            self.assertIn("owner", approve.await_args.args[0])
            self.send.assert_awaited_once_with("### Codex\n\nCodex's answer")
        self.codex.reply.reset_mock()
        self.send.reset_mock()

    async def test_connection_requires_local_approval_and_is_bound_to_sender_and_session(self):
        route = self.bridge.handle
        self.assertIsNone(await route("public", "room", "Find a PDF skill", self.send))
        self.assertIn("private", await route("owner", "", "Codex: Hello", self.send))
        await self.connect()
        self.assertIn("already in use", await route("other", "room", "Codex: Hello", self.send))
        self.assertIsNone(await route("other", "room", "Build an app", self.send))
        self.assertIsNone(await route("owner", "other-room", "Build an app", self.send))
        self.codex.reply.assert_not_awaited()
        result = await route("owner", "room", "Build an app", self.send, "msg-1")
        self.assertIn("Codex's answer", result)
        self.assertIn("already received", await route("owner", "room", "Build an app", self.send, "msg-1"))
        self.codex.reply.assert_awaited_once_with("Build an app")
        self.send.assert_not_awaited()

    async def test_slow_replies_release_the_asi_turn_and_deliver_later(self):
        await self.connect()
        finish = asyncio.Event()

        async def slow(_text):
            await finish.wait()
            return "Finished"

        self.codex.reply.side_effect = slow
        with patch("codex_bridge.INLINE_REPLY_SECONDS", 0.01):
            result = await self.bridge.handle("owner", "room", "Run my task", self.send, "msg-1")
        self.assertIn("working", result)
        self.send.assert_not_awaited()
        finish.set()
        await asyncio.wait_for(self.bridge.delivery, 1)
        self.send.assert_awaited_once_with("### Codex\n\nFinished")
        result = await self.bridge.handle("owner", "room", "Codex status", self.send)
        self.assertIn("Finished", result)
        self.codex.reply.assert_awaited_once()

    async def test_declining_connection_prevents_codex_access(self):
        with patch("codex_bridge.yes_no", new_callable=AsyncMock, return_value=False):
            await self.bridge.handle("owner", "room", "Codex: Hello", self.send)
            await asyncio.wait_for(self.bridge.connection, 1)
        self.send.assert_awaited_once_with("The local Codex connection was declined.")
        self.assertIsNone(await self.bridge.handle("owner", "room", "A plain request", self.send))
        self.codex.reply.assert_not_awaited()


class LocalApprovalTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_skillforge_checkboxes_are_forwarded_to_the_terminal(self):
        app = object.__new__(CodexApp)
        app._send = AsyncMock()
        request = {"id": 8, "method": "mcpServer/elicitation/request",
                   "params": {"serverName": "unexpected", "requestedSchema": {"properties": {"approve": {}}}}}
        with patch("codex_bridge.yes_no", new_callable=AsyncMock) as ask:
            await app._approval(request)
            ask.assert_not_awaited()
            self.assertEqual(app._send.await_args.args[0]["result"]["action"], "cancel")
            request["params"].update(
                serverName="skillforge",
                message="Install skill: pdf\nPull repository source: demo/pdf",
                requestedSchema={"properties": {"install_skill": {}, "pull_repository": {}}},
            )
            ask.side_effect = [False, True]
            await app._approval(request)
        self.assertEqual(app._send.await_args.args[0]["result"], {
            "action": "accept", "content": {"install_skill": False, "pull_repository": True},
        })
