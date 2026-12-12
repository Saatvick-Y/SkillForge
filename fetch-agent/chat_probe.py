"""Time real Chat Protocol handlers with local delivery and telemetry disabled."""
import asyncio
import json
import logging
import os
import time
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from uagents_core.contrib.protocols.chat import ChatMessage, ChatAcknowledgement, TextContent, StartSessionContent
import agent


async def run():
    with patch.dict(os.environ, AGENT_SEED="probe-only-never-register"), patch("uagents.Agent") as sdk:
        agent.create_uagent()
        proto = sdk.return_value.include.call_args.args[0]
        assert sdk.return_value.include.call_args.kwargs["publish_manifest"]
    handler = proto.signed_message_handlers[ChatMessage.build_schema_digest(ChatMessage)]
    query = "Find Python PDF extraction repos and skills for offline use"
    samples = []
    for label, content in (("control",StartSessionContent()),("cold",TextContent(type="text", text=query)),
                           ("warm",TextContent(type="text", text=query))):
        events = []
        async def send(sender, msg):
            events.append((msg, round(1000*(time.perf_counter()-start),1)))
        msg = ChatMessage(timestamp=datetime.now(timezone.utc),msg_id=uuid4(),content=[content])
        start = time.perf_counter()
        with patch.object(agent,"track_shipmas_user") as ping:
            await handler(SimpleNamespace(send=send,logger=logging.getLogger("probe")),"probe",msg)
            assert ping.call_count == (0 if label=="control" else 1)
        ack,ack_ms = events[0]
        assert isinstance(ack,ChatAcknowledgement) and ack.acknowledged_msg_id == msg.msg_id
        if label=="control":
            assert len(events)==1
            continue
        reply,reply_ms = events[1]
        assert reply_ms<15000 and isinstance(reply,ChatMessage)
        output=reply.content[0].text
        assert "github.com/" in output and "/SKILL.md)" in output, output
        samples.append(dict(run=label,ack_ms=ack_ms,reply_ms=reply_ms,status=output.split("status: ")[-1].split(" |")[0]))
    print(json.dumps(samples,indent=2))

if __name__=="__main__":
    asyncio.run(run())

