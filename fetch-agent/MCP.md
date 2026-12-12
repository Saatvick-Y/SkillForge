# SkillForge in Claude Code

A local MCP server (stdio) that lets a coding agent find repositories and skills, install the ones you approve into your project, and build from a written handoff. It runs on your computer and is separate from the Fetch.ai worker. It reads no `.env` file.

## Setup

Needs Python 3.11 or newer and Claude Code.

```powershell
cd C:\path\to\SkillForge\fetch-agent
py -3.13 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-mcp.txt
```

Then, **from the folder of the project you want to build**:

```powershell
claude mcp add --transport stdio skillforge -- "C:\path\to\SkillForge\fetch-agent\.venv\Scripts\python.exe" "C:\path\to\SkillForge\fetch-agent\mcp_server.py"
```

On macOS or Linux use `.venv/bin/python`. The default scope is `local` (this project, only you). `--scope project` writes a shared `.mcp.json` instead, which Claude Code asks you to approve on first use. Check the connection with `/mcp` inside Claude Code. Syntax follows the [Claude Code MCP documentation](https://code.claude.com/docs/en/mcp).

The server writes only inside the project it was started for. Pass `--project <dir>` after `mcp_server.py` to set that folder explicitly.

**GitHub token (recommended).** Without one GitHub allows 60 requests an hour, a handful of searches. Set a read-only, public-repository token in the terminal before starting `claude`:

```powershell
$env:GITHUB_TOKEN = "<your token>"
```

## Example prompt

> Use SkillForge to find resources for this: build an offline Python/Pygame platformer using MIT-licensed resources. Show me the options, preview anything before installing it, then create the handoff and build it.

## Tools

| Tool | What it does | Writes |
| --- | --- | --- |
| `discover_resources` | Searches GitHub and skill collections. Takes `task`, `refinement`, `language`, `framework`, `platform`, `license`, `offline`, `hardware`, `clear`, `new_project` | The brief and last results in `.skillforge/` |
| `preview_install` | Pins the commit and lists every file, the licence, destination, conflicts and warnings | A plan in `.skillforge/plans/` |
| `install_approved` | Asks you in a dialog, then writes exactly the previewed files | `.claude/skills/<name>/` or `.skillforge/references/<repo>/` |
| `list_installed` | Shows installed resources and whether they changed | Nothing |
| `remove_installed` | Deletes what SkillForge wrote, keeps files you edited, restores overwritten originals | Removes files |
| `create_handoff` | Requirements, pinned repositories, installed skills, uncertainties, plan, acceptance criteria and checks | `.skillforge/handoff.md` |

## Approval

A plan ID is a digest of the commit, file hashes, destination, existing files and overwrite choice. A different selection gives a different ID and needs a new approval, and each approval works once.

`install_approved` asks **you**, through Claude Code's own dialog; the model only supplies the plan ID. A client that cannot show dialogs, such as headless `claude -p`, gets an error with a command you run in a terminal:

```powershell
python mcp_server.py --project <dir> approve <plan_id>
```

This protects against the model approving through SkillForge. It is not a sandbox: a coding agent you allow to write files or run commands can change your project without using SkillForge at all.

## Safety rules

- Nothing downloaded is executed, imported or installed as a dependency.
- Every file is fetched at the pinned commit and checked against its git hash. All files are verified before the first write, and a failed write is rolled back.
- Refused: unsafe or traversing paths, symlinks, submodules, executables, `.claude/` or `.mcp.json` inside a resource, links out of your project, and oversized resources (skills: 150 files, 300 KB each, 1.5 MB total; repositories: 300 files, 1 MB each, 8 MB total).
- Skills are refused if they would run shell commands or pre-approve tools (inline `` !`command` `` blocks, `hooks`, `allowed-tools`, `shell`). Some legitimate skills use these; review and copy them by hand.
- `CLAUDE.md` and `AGENTS.md` are left out and listed in the preview.
- Attribution is kept: each install includes `SKILLFORGE_SOURCE.md` and any licence file. `.skillforge/manifest.json` records files and commits.
- Repository and skill text is untrusted. Read it before letting an agent act on it, including any scripts a skill contains.

## Limits

- Matching is keyword based. It does not read code, so compatibility with your language, platform, offline use or hardware is **unverified**.
- A licence shown for a skill comes from its frontmatter or its repository. SkillForge does not check what the licence text actually says.
- Negative requirements ("no backend") are kept in the brief but do not filter results.
- A later message only replaces a licence requirement when it is phrased strictly ("only", "must"), or when `license` is passed explicitly.
- The handoff plan is a template for your project type. The coding agent should refine it after reading the resources.
- A valid skill file can still be thin or poor. Only obviously unfilled templates are skipped, so read a skill before installing it.
- Strict licence filters can leave few or no skills, because many skills declare no standard licence.
- Public GitHub repositories only.

## Tests

```powershell
.\.venv\Scripts\python -m pip install -r requirements.txt -r requirements-mcp.txt
.\.venv\Scripts\python -X utf8 -m unittest
```

The tests simulate GitHub. They do not check live search quality or a real Claude Code build.
