"""Read the public registration and check mailbox access without fetching user text."""
import json
import os

import httpx
from dotenv import load_dotenv
from uagents.mailbox import MailboxClient
from uagents_core.config import AgentverseConfig
from uagents_core.identity import Identity


def main():
    load_dotenv()
    seed = os.getenv("AGENT_SEED","").strip()
    if not seed:
        raise SystemExit("Set AGENT_SEED in the private environment.")
    identity = Identity.from_seed(seed,0)
    config = AgentverseConfig()
    mailbox = MailboxClient(identity,config)
    with httpx.Client(timeout=5) as client:
        registration = client.get(f"{config.almanac_api}/agents/{identity.address}")
        registration.raise_for_status()
        record = registration.json()
        with client.stream("GET", f"{config.agents_api}/{identity.address}/mailbox",
                           headers={"Authorization":"Agent "+mailbox.attestation}) as response:
            code = response.status_code
    print(json.dumps({"address":identity.address,"address_matches":record.get("address")==identity.address,
                      "status":record.get("status"),"protocols":record.get("protocols"),
                      "mailbox_http_status":code},indent=2))
    if code != 200 or record.get("address")!=identity.address:
        raise SystemExit(1)


if __name__=="__main__":
    main()
