# Running SkillForge

Use Python 3.11. From this directory, create a virtual environment and install `requirements.txt`. Copy `.env.example` to `.env` for a new instance. For the registered SkillForge instance, reuse its existing private environment and stable seed.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -X utf8 agent.py --local-test "Find Python PDF extraction repos and skills for offline use"
.\.venv\Scripts\python -m unittest -q
.\.venv\Scripts\python -X utf8 chat_probe.py
```

The local test runs the same query handler used for chat and skips usage reporting. The probe needs network access to GitHub. It measures the real chat handler with a local transport and disables telemetry. The automated smoke tests use fixtures and a loopback HTTP server.

## Identity and mailbox

For a fresh identity, generate a secret with Python's `secrets.token_hex(24)` and save it as `AGENT_SEED` in your private environment. Run `python register_stub.py` to print the address. Use `python agent.py` to run the worker. Open its Inspector link on the worker's computer, sign in, connect a mailbox and use the supplied profile description. Set `NEXT_PUBLIC_FETCH_HANDLE` to the handle confirmed in Agentverse. Open its direct ASI:One link and test the sample prompt. Keep the worker running for judging.

## Data sources and configuration

- GitHub's public REST API supplies repository metadata, recursive trees and blobs. Queries contain extracted search terms. The optional read-only `GITHUB_TOKEN` increases the GitHub API quota. Scope it to public repositories.
- Skill discovery checks three public collections and searches for more by task. An optional `VERCEL_OIDC_TOKEN` enables skills.sh as the additional catalog. Every recommendation requires an exact SKILL.md blob with a valid name and description. Coverage depends on candidate names and GitHub quotas.
- Six concurrent requests per query, bounded candidate counts, a 3.5-second request timeout, an 11.5-second discovery budget and a 15-second handler guard bound the workload. A 64-entry, 120-second process cache reduces repeat requests.
- Relevance, language, license, freshness and explicit compatibility evidence determine rank. Ties use name and URL. License restrictions use reported SPDX values or the skill's own declaration. Check associated license files when terms are unspecified. Last push is a repository-level signal. Hardware and offline suitability may need a separate trial.
- The deterministic discovery path does not require inference credentials. The starter's optional inference adapter caps its HTTP timeout at 12 seconds.
- Put `MS_PROJECT_ID=esslope` and the project ingest key in the private environment for this entry. Only genuine nonempty incoming chat turns trigger HMAC telemetry. Local probes are excluded. The dashboard confirms live ingestion after a real conversation.

## Background deployment

To check the live mailbox, run `python check_mailbox.py` with the same private environment. It verifies that the registered address matches the seed and prints the signed mailbox HTTP status. A 200 confirms access. A 404 means the account connection is still pending.

Build from the repository root with `docker build -t skillforge .`. Use a single always-on worker with `docker run -d --restart unless-stopped --env-file <private-env-file> skillforge`. Pass the same seed and confirmed mailbox configuration via the host's secret settings. Stop the old worker before starting another on the same identity. The mailbox worker needs outbound HTTPS and can run without a published HTTP port. Use the original local Inspector for initial account connection.

