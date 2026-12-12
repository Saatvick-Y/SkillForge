<div align="center">

# 🛠️ SkillForge

![A PDF extraction request goes into SkillForge and returns a GitHub repository and a verified skill file.](docs/images/skillforge-overview.svg)

**Describe a coding task. Get the best GitHub projects and agent skills to start from, with evidence for each pick.**

A Fetch.ai uAgent that searches GitHub live, checks every `SKILL.md` file it recommends, and ranks the results against your language, license and platform requirements.

[![Python 3.11](https://img.shields.io/badge/python-3.11-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/release/python-3110/)
[![Fetch.ai uAgents](https://img.shields.io/badge/Fetch.ai-uAgents-1D2B53)](https://fetch.ai/docs)
[![Chat Protocol](https://img.shields.io/badge/ASI%3AOne-Chat%20Protocol-6E44FF)](https://asi1.ai)
[![Docker](https://img.shields.io/badge/docker-ready-2496ED?logo=docker&logoColor=white)](Dockerfile)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**[Try the ASI:One demo](https://asi1.ai/ai/agent1qg66rm5xmwr9emtpqfflz8z96umm25n266kxle39p6gehm0457z92rvup5h)** ·
[Set up SkillForge in Codex or Claude Code](fetch-agent/MCP.md) ·
[Connect ASI:One to your Codex](fetch-agent/MCP.md#chat-with-codex-in-asione) ·
[Agentverse profile](https://agentverse.ai/agents/details/agent1qg66rm5xmwr9emtpqfflz8z96umm25n266kxle39p6gehm0457z92rvup5h/profile)

[Run it locally](#-getting-started) ·
[Architecture](#-architecture) ·
[Contributors](#-contributors)

</div>

---

## 📖 Table of contents

- [Why SkillForge](#-why-skillforge)
- [Features](#-features)
- [Example](#-example)
- [Architecture](#-architecture)
- [How ranking works](#-how-ranking-works)
- [Tech stack and tools](#-tech-stack-and-tools)
- [Project structure](#-project-structure)
- [Getting started](#-getting-started)
- [Configuration](#-configuration)
- [Deployment](#-deployment)
- [Testing](#-testing)
- [Security and privacy](#-security-and-privacy)
- [Roadmap](#-roadmap)
- [Contributors](#-contributors)
- [License and acknowledgements](#-license-and-acknowledgements)

---

## 💡 Why SkillForge

Starting a feature usually means searching GitHub, opening a dozen tabs and guessing which project is maintained and licensed for your use. Agent skills (`SKILL.md` files for Claude, Codex and similar coding agents) are scattered across many repositories, with no easy way to tell a real one from a broken one.

SkillForge does that search for you in one chat message:

- It reads your request and pulls out the **task, language, license and platform**.
- It searches **GitHub repositories** and **public skill collections** in parallel.
- It **opens each `SKILL.md`** and only recommends skills whose header has a valid `name` and `description`.
- It returns **up to 3 repositories and 3 skills**, each with a link, the reason it matched, its license and its last update.

Public discovery is **read-only**. The local SkillForge connector can [install the resources you approve](fetch-agent/MCP.md), including when you opt in to the private ASI:One bridge to your Codex project.

---

## ✨ Features

| | Feature | Details |
| --- | --- | --- |
| 🔎 | **Live GitHub discovery** | Searches public repositories, skipping archived and private ones |
| 🧩 | **Checked agent skills** | Scans `anthropics/skills`, `openai/skills`, `vercel-labs/agent-skills` and task-specific skill repos |
| 📐 | **Requirement parsing** | Detects languages, SPDX licenses, offline use, RAM limits and platforms |
| ⚖️ | **Explainable ranking** | Every result shows the terms, language and license it matched |
| 💬 | **Follow-up refinement** | Messages like *"Only MIT"* refine the previous search |
| ⏱️ | **15-second handler guard** | A handler deadline returns a fallback on timeout; ASI:One delivery time requires a live test |
| 🧠 | **Short-term memory** | Keeps the last 4 turns per user for 30 minutes |
| ⚡ | **Response cache** | Repeat queries answer from a 120-second in-memory cache |
| 📊 | **Privacy-safe telemetry** | Usage pings carry only an HMAC-hashed user ID |
| 🐳 | **Container-ready** | Runs as a non-root Docker worker with no public port |
| 🔌 | **Codex and Claude Code integration** | A local [MCP server](fetch-agent/MCP.md) for discovery, approved installs pinned to a commit, and a build handoff |

---

## 🎬 Example

> **You:** Find Python PDF extraction repos and skills for offline use.

```text
### SkillForge

Looking for pdf, extraction · python, offline

Repositories
- jsvine/pdfplumber — Plumb a PDF for detailed information about each char,
  rectangle, line … and easily extract text and tables.
  (matches pdf, extraction, Python, MIT, pushed 2026-11-21)
- …

Agent skills
- anthropics/skills / pdf — Use this skill whenever the user wants to do
  anything with PDF files …
- openai/skills / pdf — Use when tasks involve reading, creating, or
  reviewing PDF files …

Confirm before use: offline operation.

status: completed | model: SkillForge rules | latency: 1559 ms
```

Follow up with **"Only MIT"** to keep only MIT-licensed results.

---

## 🏗️ Architecture

### System overview

```mermaid
flowchart LR
    accTitle: SkillForge system overview
    accDescr: An ASI:One request reaches the SkillForge worker through the Agentverse mailbox. The worker searches GitHub, checks skill files, ranks the results and replies through the mailbox.
    U(["👤 User<br/>ASI:One chat"]) -->|ChatMessage| AV["Agentverse<br/>mailbox"]
    AV --> W

    subgraph W ["SkillForge worker (uAgent)"]
        direction TB
        H["Chat Protocol handler<br/>ack · history · 15 s deadline"]
        P["Requirement parser<br/>terms · language · license · platform"]
        F["Parallel fetchers<br/>6 concurrent · 3.5 s timeout · 2 MB cap"]
        V["SKILL.md checker<br/>YAML header: name + description"]
        R["Ranker<br/>score · tie-break by name"]
        C[("In-memory cache<br/>64 entries · 120 s")]
        H --> P --> F --> V --> R --> H
        F <--> C
    end

    F -->|REST| GH[("GitHub API<br/>search · trees · blobs")]
    F -.->|optional| SS[("skills.sh catalog")]
    H -.->|HMAC-hashed ping| MS[("Merry Shipmas<br/>telemetry")]
    W -->|register · renew| AL[("Fetch.ai Almanac")]
    H -->|reply| AV --> U

    classDef conversation fill:#ede7ff,stroke:#7456be,color:#25134c
    classDef source fill:#e4f0ff,stroke:#4979aa,color:#142d49
    classDef verification fill:#dcf4eb,stroke:#4a897b,color:#143d37
    class U,AV conversation
    class GH,SS source
    class V,R verification
```

### Request lifecycle

```mermaid
sequenceDiagram
    autonumber
    participant U as User (ASI:One)
    participant A as SkillForge agent
    participant D as Discovery engine
    participant G as GitHub API

    U->>A: ChatMessage("Find Python PDF extraction…")
    A-->>U: ChatAcknowledgement (instant)
    A->>A: Hashed usage ping (background)
    A->>D: discover(prompt) under 15 s deadline
    par Repository search
        D->>G: search/repositories
    and Skill collections
        D->>G: repos/{owner}/{repo}/git/trees (recursive)
        D->>G: git/blobs/{sha} → read SKILL.md
    end
    D->>D: Check headers, score, keep top 3 + 3
    D-->>A: Ranked results + status
    A-->>U: ChatMessage (Markdown reply)
```

### Components

| Module | Responsibility |
| --- | --- |
| [`agent.py`](fetch-agent/agent.py) | Builds the uAgent, handles Chat Protocol messages, enforces the reply deadline and keeps per-user history |
| [`skillforge.py`](fetch-agent/skillforge.py) | Discovery engine: requirement parsing, GitHub and skills.sh fetching, `SKILL.md` checks, ranking and reply formatting |
| [`fetch_users_ping.py`](fetch-agent/fetch_users_ping.py) | Non-blocking, fail-safe usage ping with an HMAC-SHA256 hashed user ID |
| [`llm_client.py`](fetch-agent/llm_client.py) | Optional OpenAI-compatible inference adapter (Nebius or OpenAI) kept from the starter; discovery does not need it |
| [`check_mailbox.py`](fetch-agent/check_mailbox.py) | Confirms the seed's address matches the registration and checks mailbox access |
| [`register_stub.py`](fetch-agent/register_stub.py) | Prints the agent address, profile URL and setup checklist |
| [`chat_probe.py`](fetch-agent/chat_probe.py) | Times the real chat handler locally, with telemetry turned off |
| [`mcp_server.py`](fetch-agent/mcp_server.py) | Local stdio MCP server for Codex and Claude Code, using the same discovery engine |
| [`codex_bridge.py`](fetch-agent/codex_bridge.py) | Relays one approved ASI:One conversation to a signed-in local Codex project |
| [`installer.py`](fetch-agent/installer.py) | Preview, approval-gated install and removal of skills and repository references |
| [`project.py`](fetch-agent/project.py) | Keeps the brief across refinements and writes the handoff |

---

## ⚖️ How ranking works

Each candidate must match at least one task term (skills may also match a related domain word). It then gets a transparent score:

| Signal | Points |
| --- | --- |
| Each matched task term (including related names such as `pdfplumber` for `pdf`) | **+12** |
| Language matches the request | **+10** |
| License matches the requested license, or is permissive when you ask for "permissive" | **+12** |
| Other permissive license (MIT, Apache-2.0, BSD, ISC) | **+3** |
| Mentions offline or local-first use when you ask for it | **+6** |
| Each requested platform mentioned | **+3** |
| Skill matches only a related domain word (for example `game` for `pygame`) | **+4** |
| Repository stars, on a log scale | **0 to +10** |
| Pushed in the last 180 days / 2 years / older | **+6 / +2 / −4** |

With a strict request (*"only"*, *"must"*, *"required"* plus a license), anything with a different license is removed. Ties are broken by name and URL, so the same input always gives the same order.

---

## 🧰 Tech stack and tools

| Layer | Technology | Used for |
| --- | --- | --- |
| Language | **Python 3.11** | Async runtime (`asyncio.gather`, `asyncio.timeout`) |
| Agent framework | **[Fetch.ai uAgents](https://github.com/fetchai/uAgents)** | Agent identity, Almanac registration, mailbox transport |
| Messaging | **uagents-core Chat Protocol** | ASI:One-compatible `ChatMessage` and `ChatAcknowledgement` |
| Agent network | **Agentverse · Almanac · ASI:One** | Hosting the mailbox, discovery and the chat interface |
| MCP server | **[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)** (`mcp` 2.x), Pydantic | Local tools: search, preview, approved install, removal and handoff |
| MCP client | **Codex** or **[Claude Code](https://claude.com/claude-code)** | Calls the local server and uses installed project skills ([setup](fetch-agent/MCP.md)) |
| HTTP client | **[httpx](https://www.python-httpx.org/)** | Async streaming requests with size and time limits |
| Parsing | **[PyYAML](https://pyyaml.org/)** | Safe parsing of `SKILL.md` headers |
| Data sources | **GitHub REST API**, **skills.sh** (optional) | Repository metadata, file trees and skill files |
| Config | **python-dotenv** | Loading the private `.env` |
| Optional inference | **Nebius Token Factory / OpenAI-compatible API** | Starter adapter, not on the discovery path |
| Telemetry | **HMAC-SHA256** | Hashed, privacy-safe usage pings |
| Container | **Docker** (`python:3.11-slim`) | Non-root, always-on worker |
| Testing | **unittest**, `httpx.MockTransport`, loopback HTTP server | Offline, repeatable tests |

---

## 📁 Project structure

```text
SkillForge/
├── Dockerfile              # Non-root python:3.11-slim worker image
├── LICENSE                 # MIT
├── README.md
├── SUBMISSION.md           # Hackathon entry, measured results, feedback log
└── fetch-agent/
    ├── agent.py            # uAgent + Chat Protocol handler (entry point)
    ├── skillforge.py       # Discovery, checking and ranking engine
    ├── fetch_users_ping.py # Hashed usage telemetry
    ├── llm_client.py       # Optional OpenAI-compatible adapter
    ├── check_mailbox.py    # Registration and mailbox check
    ├── register_stub.py    # Address and setup checklist
    ├── chat_probe.py       # Local latency probe of the real handler
    ├── mcp_server.py       # MCP server for Codex and Claude Code
    ├── installer.py        # Preview, install and removal
    ├── project.py          # Brief and handoff
    ├── MCP.md              # Coding client setup and safety rules
    ├── test_discovery.py   # Discovery, cache, telemetry and follow-up tests
    ├── test_smoke.py       # Handler, deadline and telemetry smoke tests
    ├── test_workflow.py    # Brief, install, removal and handoff tests
    ├── test_mcp.py         # MCP tool and approval tests
    ├── PROFILE.md          # Agentverse profile text
    ├── README.md           # Operator guide
    ├── requirements.txt
    ├── requirements-mcp.txt
    └── .env.example
```

---

## 🚀 Getting started

### Prerequisites

- Python **3.11+**
- A GitHub token with read-only access to public repositories (optional, but strongly recommended)
- An [Agentverse](https://agentverse.ai) account to connect the mailbox

### 1. Install

```bash
git clone https://github.com/Saatvick-Y/SkillForge.git
cd SkillForge/fetch-agent
python -m venv .venv
# Windows: .\.venv\Scripts\activate   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

### 2. Create an agent identity

```bash
python -c "import secrets; print(secrets.token_hex(24))"   # paste into AGENT_SEED in .env
python register_stub.py                                    # prints your agent address
```

### 3. Try a query locally (no agent network needed)

```bash
python -X utf8 agent.py --local-test "Find Python PDF extraction repos and skills for offline use"
```

### 4. Run the agent

```bash
python agent.py
```

Open the Inspector link it prints, sign in to Agentverse and choose **Connect → Mailbox**. Then chat with the agent from ASI:One. The full operator guide is in [`fetch-agent/README.md`](fetch-agent/README.md).

---

## ⚙️ Configuration

| Variable | Required | Default | Purpose |
| --- | :---: | --- | --- |
| `AGENT_SEED` | ✅ | — | Secret seed for the agent's identity. Keep it private and stable |
| `AGENT_NAME` | | `skillforge` | Agent name |
| `AGENT_PORT` | | `8001` | Local port for the Inspector |
| `AGENT_MAILBOX` | | `true` | Receive messages through the Agentverse mailbox |
| `NEXT_PUBLIC_FETCH_HANDLE` | | — | Your claimed ASI:One handle |
| `GITHUB_TOKEN` | Recommended | — | Raises GitHub's rate limit. Use a read-only, public-repo token |
| `VERCEL_OIDC_TOKEN` | | — | Turns on the skills.sh catalog |
| `AGENT_SLA_SECONDS` | | `15` | Reply deadline (capped at 15) |
| `MS_PROJECT_ID` / `MS_INGEST_KEY` | | — | Merry Shipmas usage telemetry |
| `MS_USERS_ENDPOINT` | | Shipmas API | Telemetry endpoint |
| `MS_TELEMETRY_DEBUG` | | — | Set to `1` to log telemetry HTTP status |
| `NEBIUS_API_KEY` / `NEBIUS_MODEL_ID` / `OPENAI_API_KEY` | | — | Optional inference adapter only |

> [!IMPORTANT]
> Never commit `.env`. Run **one** worker per seed: two workers with the same identity split incoming messages.

---

## ☁️ Deployment

SkillForge runs as a single always-on worker. It needs outbound HTTPS only, with no public port.

```bash
docker build -t skillforge .
docker run -d --restart unless-stopped --env-file fetch-agent/.env --name skillforge skillforge
```

Any container host with background workers fits (Railway, Render, Fly.io or a VPS). Put the `.env` values in the host's secret settings rather than in the image. The mailbox is tied to the agent's address, so it keeps working after you move the worker. Keep the worker online so its Almanac registration keeps renewing.

---

## 🧪 Testing

```bash
cd fetch-agent
python -m unittest -q          # offline tests: fixtures, mock transport, loopback server
python -X utf8 chat_probe.py   # live latency probe of the real handler (needs GitHub access)
```

The tests cover controlled GitHub responses, `SKILL.md` checks, license filtering, caching, follow-up context, upstream errors, the reply deadline, and telemetry hashing and failure handling.

Signed mailbox access returned HTTP 200 during testing. The owner received a real Codex reply in ASI:One through the private bridge. See [`SUBMISSION.md`](SUBMISSION.md) for observed results and pending checks.

---

## 🔒 Security and privacy

- **No code execution by SkillForge:** discovery reads public metadata and skill text. The local connector writes only the files you approve, and SkillForge does not run them.
- **Bounded work:** 6 concurrent requests, 3.5-second request timeout, 2 MB response cap, 11.5-second discovery budget and a 15-second reply deadline.
- **Safe parsing:** `SKILL.md` headers are parsed with `yaml.safe_load`, and oversized files are skipped.
- **Private telemetry:** the user ID is hashed with HMAC-SHA256 before it leaves the worker. Message text is never sent or logged.
- **Least privilege:** the Docker image runs as a non-root user.

---

## 🗺️ Roadmap

- [ ] Reply to greetings and add a `help` command without running a search
- [x] Use repository stars as a ranking signal
- [x] Install approved skills into a project from Codex or Claude Code
- [ ] Search with more of the request's keywords and better language detection
- [x] Keep the original task across longer follow-up conversations
- [ ] Escape third-party text in replies
- [ ] Pin dependency versions for reproducible builds
- [ ] Persist conversation history across restarts

---

## 👥 Contributors

<table>
  <tr>
    <td align="center">
      <a href="https://github.com/Saatvick-Y">
        <img src="https://github.com/Saatvick-Y.png?size=100" width="100" alt="Saatvick-Y"/><br/>
        <sub><b>Saatvick-Y</b></sub>
      </a>
    </td>
    <td align="center">
      <a href="https://github.com/Pragatish616">
        <img src="https://github.com/Pragatish616.png?size=100" width="100" alt="Pragatish Natarajan"/><br/>
        <sub><b>Pragatish Natarajan</b></sub>
      </a>
    </td>
  </tr>
</table>

Contributions are welcome. Open an issue to discuss a change, or send a pull request with tests.

---

## 📄 License and acknowledgements

Released under the [MIT License](LICENSE).

SkillForge is built on the MIT-licensed [official Merry Shipmas Fetch.ai starter](https://github.com/nerdconf/shipmas-starter/tree/2a29cf66959a647e1ce2c4decc582ecf13caecbb/fetch-agent) and keeps the original NERDCONF copyright notice. Built for the **Merry Shipmas** hackathon, Fetch.ai *"Get your agent hired"* challenge. See [`SUBMISSION.md`](SUBMISSION.md) for the entry details.

<div align="center">
<sub>If SkillForge saved you a search, consider giving it a ⭐</sub>
</div>
