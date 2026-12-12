"""Opt-in, single-conversation bridge from ASI:One to a local Codex workspace."""

import asyncio
import json
import os
import re
import sys
import time
import tomllib
from contextlib import suppress
from pathlib import Path
from typing import Awaitable, Callable

ROUTING_MENTION = re.compile(r"^\s*(?:\*\*)?@agent1[02-9ac-hj-np-z]{59}(?:\*\*)?\s*", re.I)
STATUS = re.compile(r"^/?codex\s+status\s*$", re.I)
CODEX_PREFIX = re.compile(r"^/?codex:\s*", re.I)
REQUEST_COOLDOWN = 10
SESSION_WINDOW = 1800
INLINE_REPLY_SECONDS = 9
TURN_TIMEOUT_SECONDS = 150
MAX_REPLY = 3400
APPROVAL_FIELDS = frozenset({"approve", "install_skill", "pull_repository"})
SYSTEM_ENV = {
    "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "USERPROFILE", "HOME", "APPDATA",
    "LOCALAPPDATA", "PROGRAMDATA", "TEMP", "TMP", "HOMEDRIVE", "HOMEPATH", "USERNAME", "CODEX_HOME",
}


class BridgeError(Exception):
    """A bridge error whose message is safe to return in chat."""


async def yes_no(prompt: str, title: str = "SkillForge approval") -> bool:
    if os.name == "nt":
        import ctypes

        flags = 0x04 | 0x20 | 0x100 | 0x10000 | 0x40000  # Yes/No, question, default No, foreground, topmost
        return await asyncio.to_thread(ctypes.windll.user32.MessageBoxW, None, prompt, title, flags) == 6
    if sys.stdin.isatty():
        return (await asyncio.to_thread(input, prompt + " [y/N] ")).strip().lower() == "y"
    return False


class CodexApp:
    """One ephemeral Codex thread, with approvals answered at the local terminal."""

    def __init__(self, project: Path, executable: str = "codex"):
        self.project = project.resolve()
        self.executable = executable
        config = self.project / ".codex" / "config.toml"
        try:
            with config.open("rb") as file:
                server = tomllib.load(file)["mcp_servers"]["skillforge"]
            command, arguments = server["command"], server["args"]
            if Path(arguments[arguments.index("--project") + 1]).resolve() != self.project:
                raise ValueError("Project mismatch")
        except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
            raise BridgeError("Set up the SkillForge connector in the chosen Codex project first.") from exc
        self.command, self.arguments = command, arguments
        self.process = None
        self.thread_id = None
        self.counter = 0

    async def _send(self, message: dict) -> None:
        self.process.stdin.write((json.dumps({"jsonrpc": "2.0", **message}) + "\n").encode())
        await self.process.stdin.drain()

    async def _receive(self) -> dict:
        line = await self.process.stdout.readline()
        if not line:
            raise BridgeError("Codex closed its local session. Check that the CLI is signed in.")
        return json.loads(line)

    async def _approval(self, message: dict) -> None:
        method, params = message["method"], message.get("params", {})
        if method == "mcpServer/elicitation/request":
            fields = params.get("requestedSchema", {}).get("properties", {})
            if (params.get("serverName") != "skillforge" or not fields
                    or not set(fields).issubset(APPROVAL_FIELDS)):
                result = {"action": "cancel", "content": None}
            else:
                summary = str(params.get("message", "Review the SkillForge proposal."))[:12000]
                summary = "".join(char for char in summary if char.isprintable() or char == "\n")
                print("\nSkillForge is waiting for your local approval.\n" + summary, flush=True)
                choices = {}
                for field, label in (("approve", "Install the displayed resource"),
                                     ("install_skill", "Install the listed skill"),
                                     ("pull_repository", "Pull the listed repository")):
                    if field in fields:
                        # With a single offer, only ask about the item shown in the message.
                        if field == "install_skill" and "Install skill:" not in summary:
                            choices[field] = False
                        elif field == "pull_repository" and "Pull repository source:" not in summary:
                            choices[field] = False
                        else:
                            choices[field] = await yes_no(label + "?\n\n" + summary[:2400])
                result = {"action": "accept", "content": choices} if any(choices.values()) else {
                    "action": "decline", "content": None
                }
        elif method in ("item/commandExecution/requestApproval", "item/fileChange/requestApproval"):
            result = {"decision": "decline"}
        elif method == "item/permissions/requestApproval":
            result = {"permissions": {}, "scope": "turn"}
        else:
            await self._send({"id": message["id"], "error": {"code": -32601, "message": "Not supported by this bridge."}})
            return
        await self._send({"id": message["id"], "result": result})

    async def _request(self, method: str, params: dict, events: list | None = None) -> dict:
        self.counter += 1
        request_id = self.counter
        await self._send({"id": request_id, "method": method, "params": params})
        while True:
            message = await self._receive()
            if "method" in message and "id" in message:
                await self._approval(message)
            elif message.get("id") == request_id:
                if "error" in message:
                    raise BridgeError("Codex could not start or complete the request. Check the local Codex session.")
                return message["result"]
            elif events is not None:
                events.append(message)

    async def _open(self) -> None:
        environment = {k: v for k, v in os.environ.items() if k.upper() in SYSTEM_ENV}
        # Scope this child to one local workspace and one configured MCP connector.
        command = json.dumps(self.command)
        enabled = '["discover_resources","find_and_add","confirm_add"]'
        skillforge = (f'{{command={command},args={json.dumps(self.arguments)},enabled_tools={enabled},'
                      'default_tools_approval_mode="approve"}')
        disabled = f"{{command={command},enabled=false}}"
        transport = f"{{skillforge={skillforge},node_repl={disabled},cua_repl={disabled}}}"
        self.process = await asyncio.create_subprocess_exec(
            self.executable, "app-server", "-c", "mcp_servers=" + transport,
            "-c", "features.shell_tool=false", "-c", "features.apps=false",
            "-c", "features.view_image=false", "-c", 'web_search="disabled"',
            cwd=self.project, env=environment, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=2_000_000,
        )
        await self._request("initialize", {
            "clientInfo": {"name": "skillforge-asi-bridge", "version": "1"},
            "capabilities": {"experimentalApi": True, "mcpServerOpenaiFormElicitation": True},
        })
        await self._send({"method": "initialized"})
        started = await self._request("thread/start", {
            "cwd": str(self.project), "ephemeral": True, "sandbox": "read-only",
            "approvalPolicy": "on-request",
            "developerInstructions": (
                "This is a private ASI:One relay. Work only in the assigned project and keep replies concise. "
                "Never read or disclose credentials or local configuration outside the workspace. "
                "Use SkillForge discovery for relevant requests; for installs call find_and_add then confirm_add. "
                "Wait for local human approval and never use shell commands to bypass it."
            ),
        })
        self.thread_id = started["thread"]["id"]

    async def close(self) -> None:
        process, self.process, self.thread_id = self.process, None, None
        if process is None:
            return
        process.stdin.close()
        try:
            await asyncio.wait_for(process.communicate(), 3)
        except TimeoutError:
            with suppress(ProcessLookupError):
                process.kill()
            with suppress(TimeoutError):
                await asyncio.wait_for(process.communicate(), 3)

    async def reply(self, text: str) -> str:
        try:
            async with asyncio.timeout(TURN_TIMEOUT_SECONDS):
                if self.thread_id is None:
                    await self._open()
                events = []
                result = await self._request("turn/start", {
                    "threadId": self.thread_id,
                    "input": [{"type": "text", "text": text}],
                }, events)
                turn_id = result["turn"]["id"]
                last_text = ""
                while True:
                    message = events.pop(0) if events else await self._receive()
                    if "method" in message and "id" in message:
                        await self._approval(message)
                        continue
                    params = message.get("params", {})
                    if params.get("threadId") != self.thread_id:
                        continue
                    if message.get("method") == "item/completed" and params.get("turnId") == turn_id:
                        item = params.get("item", {})
                        if item.get("type") == "agentMessage" and item.get("text"):
                            last_text = item["text"]
                    if message.get("method") == "turn/completed" and params.get("turn", {}).get("id") == turn_id:
                        if params["turn"]["status"] != "completed":
                            raise BridgeError("Codex did not complete the turn. Check that the local CLI is signed in.")
                        for name in ("AGENT_SEED", "MS_INGEST_KEY", "GITHUB_TOKEN", "NEBIUS_API_KEY", "LUXOR_API_KEY"):
                            if secret := os.getenv(name, "").strip():
                                last_text = last_text.replace(secret, "[redacted]")
                        return last_text[:MAX_REPLY] or "Codex finished without a text response."
        except BaseException:
            await self.close()
            raise


class AsiCodexBridge:
    def __init__(self, codex: CodexApp):
        self.codex = codex
        self.conversation: tuple[str, str] | None = None
        self.until = 0.0
        self.request_ids: dict[str, None] = {}
        self.pending: asyncio.Task | None = None
        self.delivery: asyncio.Task | None = None
        self.connection: asyncio.Task | None = None
        self.requested_by: tuple[str, str] | None = None
        self.accept_requests_at = 0.0

    def active(self, key: tuple[str, str]) -> bool:
        return time.monotonic() < self.until and self.conversation == key

    async def _reply(self, text: str) -> str:
        try:
            return "### Codex\n\n" + await self.codex.reply(text)
        except BridgeError as exc:
            return str(exc)
        except TimeoutError:
            return "Codex timed out. You can try another request in this conversation."
        except (OSError, ValueError, KeyError):
            return "The local Codex connection failed. Check that Codex is installed and signed in."

    async def _connect(self, key: tuple[str, str], text: str, message_id: str,
                       send_later: Callable[[str], Awaitable[None]]) -> None:
        preview = "".join(char for char in text[:500] if char.isprintable() or char == "\n")
        try:
            approved = await yes_no(
                "Connect this ASI:One conversation to your local Codex for 30 minutes?\n\n"
                f"Sender: {key[0]}\nRequest: {preview}\n\nApprove only if you just sent this request.",
                "Connect SkillForge to Codex",
            )
            if not approved:
                await send_later("The local Codex connection was declined.")
                return
            await self.codex.close()
            self.conversation, self.until = key, time.monotonic() + SESSION_WINDOW
            self.request_ids.clear()
            self.pending = asyncio.create_task(self._reply(text))
            if message_id:
                self.request_ids[message_id] = None
            reply = await self.pending
            if self.active(key):
                await send_later(reply)
        except (OSError, ValueError):
            return  # The public agent stays available if the desktop prompt cannot be shown.
        finally:
            self.requested_by = None
            self.accept_requests_at = time.monotonic() + REQUEST_COOLDOWN

    async def handle(self, sender: str, session: str, text: str,
                     send_later: Callable[[str], Awaitable[None]], message_id: str = "") -> str | None:
        text = ROUTING_MENTION.sub("", text).strip()
        key = (sender, session)
        now = time.monotonic()
        if not self.active(key):
            if STATUS.fullmatch(text):
                if self.requested_by == key:
                    return "Waiting for the Windows confirmation on the SkillForge computer."
                return "Send a message starting with Codex: to request a connection."
            if not CODEX_PREFIX.match(text):
                return None
            if not session:
                return "Open a private ASI:One conversation before requesting Codex."
            if now < self.until or now < self.accept_requests_at or (self.connection and not self.connection.done()):
                return "A local Codex session or confirmation is already in use."
            prompt = CODEX_PREFIX.sub("", text)[:6000].strip()
            if not prompt:
                return "Put a question or task after Codex:."
            self.requested_by = key
            self.connection = asyncio.create_task(self._connect(key, prompt, message_id, send_later))
            return "Approve your request in the Windows confirmation to receive the Codex reply here."
        if self.pending and not self.pending.done():
            return "Codex is still working. If it asks for installation approval, answer in the local bridge window."
        if STATUS.fullmatch(text):
            return self.pending.result() if self.pending else "Codex is connected and ready."
        text = CODEX_PREFIX.sub("", text)[:6000].strip()
        if not text:
            return "Send a question or task for Codex."
        if message_id:
            if message_id in self.request_ids:
                return "Codex already received this message. Send Codex status to view the result."
            self.request_ids[message_id] = None
            if len(self.request_ids) > 128:
                del self.request_ids[next(iter(self.request_ids))]
        self.pending = asyncio.create_task(self._reply(text))
        try:
            return await asyncio.wait_for(asyncio.shield(self.pending), INLINE_REPLY_SECONDS)
        except TimeoutError:
            async def deliver(task: asyncio.Task):
                reply = await task
                if self.active(key):
                    try:
                        await send_later(reply)
                    except Exception:
                        # The paired user can still request the completed result with Codex status.
                        pass

            self.delivery = asyncio.create_task(deliver(self.pending))
            return ("Codex is working on this. The answer will follow here. If it pauses, check the local "
                    "bridge window for an approval or send Codex status in this conversation.")
