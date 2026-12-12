# SkillForge in Codex and Claude Code

A local MCP server (stdio) that lets a coding agent find repositories and skills, install the ones you approve into your project, and build from a written handoff. It runs on your computer separately from the Fetch.ai worker.

## Setup

Use Python 3.11 or newer. On Windows, run these commands from the SkillForge repository root. This environment is separate from the Fetch worker's environment in `fetch-agent/.venv`.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r fetch-agent\requirements-mcp.txt
```

On macOS or Linux, use `python3 -m venv .venv` and `./.venv/bin/python -m pip install -r fetch-agent/requirements-mcp.txt`.

Choose the folder of the project you want to build. It can be a different repository from SkillForge. In both examples below, replace the paths to SkillForge and your project. Use an absolute path for each.

### Codex

Add this table to `.codex/config.toml` at the root of your target project. Start a new local Codex session in that folder and trust the project when prompted. Use `/mcp` to check that SkillForge is connected.

```toml
[mcp_servers.skillforge]
command = "C:/path/to/SkillForge/.venv/Scripts/python.exe"
args = ["C:/path/to/SkillForge/fetch-agent/mcp_server.py", "--client", "codex", "--project", "C:/path/to/YourProject"]
```

Approved skills go in `.agents/skills/<name>/SKILL.md`. Codex supports project MCP settings in trusted projects. [Codex MCP setup](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) · [Codex skill locations](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills)

### Claude Code

Run this **from the project you want to build**, then start Claude Code there. Check the connection with `/mcp`.

```powershell
claude mcp add --scope local --transport stdio skillforge -- "C:\path\to\SkillForge\.venv\Scripts\python.exe" "C:\path\to\SkillForge\fetch-agent\mcp_server.py" --client claude --project "$((Get-Location).Path)"
```

Approved skills go in `.claude/skills/<name>/SKILL.md`. `--scope local` enables the server for this project and your account. [Claude Code MCP setup](https://code.claude.com/docs/en/mcp) · [Claude Code skill locations](https://code.claude.com/docs/en/skills#choose-where-skills-load)

### GitHub token

Use a read-only public-repository token to raise GitHub's anonymous request limit. If you already saved a token as `GITHUB_TOKEN` in a private file, add `--github-env-file` and its absolute path to the server arguments. In the Codex example, append `"--github-env-file", "C:/path/to/SkillForge/fetch-agent/.env"` to the `args` array. In Claude Code, append `--github-env-file "C:\path\to\SkillForge\fetch-agent\.env"` to the command. The server takes only `GITHUB_TOKEN` from that file. An existing `GITHUB_TOKEN` environment variable takes precedence. Keep the token value out of the client configuration and chat.

## Chat with Codex in ASI:One

Set up the [Codex connector](#codex) in a dedicated local project. Use a signed-in Codex CLI on your `PATH` and a Fetch worker with a connected Agentverse mailbox. Stop the existing worker for that address, then start it with the project path. On Windows, run this from the SkillForge repository root using the Fetch worker's virtual environment.

```powershell
& .\fetch-agent\.venv\Scripts\python.exe -X utf8 .\fetch-agent\agent.py --codex-project "C:\path\to\YourProject"
```

Open your agent in ASI:One and send `Codex: Reply with READY`. A Windows confirmation displays the request. Click **Yes** when it matches what you sent. Codex replies in the same chat, where you can send follow-up messages for 30 minutes. Use `Codex status` to retrieve a completed answer if a delayed reply is missing.

Imports require separate Windows approvals and go into the configured project. The bridge exposes chat and SkillForge tools. Use the local Codex app for shell commands and development work. Public visitors can use regular SkillForge discovery without connecting to your Codex. Keep the local worker running while using the bridge.

## Example prompt

> Use SkillForge to find resources for this: build an offline Python/Pygame platformer using MIT-licensed resources. Show me the options, preview anything before installing it, then create the handoff and build it.

## Find and add in one request

Ask your coding agent to use SkillForge to find and add a repository, a skill, or both for your task. It ranks the relevant search results by GitHub stars, using the skill's source repository for skills. Ties keep the discovery engine's relevance order. It offers at most one eligible skill and one eligible repository.

Codex calls `find_and_add` to prepare the offer and `confirm_add` to open the approval form. Check the skill and repo separately. Approved skills go into the project's skill folder. An approved repo is pulled as a commit-pinned source snapshot into `.skillforge/references/<repo>/`. The preview shows excluded files. Large repositories can exceed the download limits, and Git history is omitted.

Declining the form or leaving an offered item unchecked on submission saves that rejection for this project, including after restart. Dismissing the form without choosing leaves the list unchanged. SkillForge will not offer replacements on the same request. If you change your mind later, you can remove the relevant ID from the local `.skillforge/approvals/rejected.json` file. Clients that cannot display the form get a terminal command to make the same choices.

## Tools

| Tool | What it does | Writes |
| --- | --- | --- |
| `discover_resources` | Searches GitHub and skill collections. Takes `task`, `refinement`, `language`, `framework`, `platform`, `license`, `offline`, `hardware`, `clear`, `new_project` | The brief and last results in `.skillforge/` |
| `find_and_add` | Select and preview up to one eligible repo and skill for an explicit add request | Offer and file plans |
| `confirm_add` | Ask what to add, pull or install approved files, and remember declines | Approved files, handoff and local rejection list |
| `preview_install` | Pins the commit and lists every file, the licence, destination, conflicts and warnings | A plan in `.skillforge/plans/` |
| `install_approved` | Asks for approval, then writes exactly the previewed files | `.agents/skills/<name>/` for Codex, `.claude/skills/<name>/` for Claude Code, or `.skillforge/references/<repo>/` |
| `list_installed` | Shows installed resources and whether they changed | Nothing |
| `remove_installed` | Deletes what SkillForge wrote, keeps files you edited, restores overwritten originals | Removes files |
| `create_handoff` | Requirements, pinned repositories, installed skills, uncertainties, plan, acceptance criteria and checks | `.skillforge/handoff.md` |

## Approval

A plan ID is a digest of the commit, file hashes, destination, existing files and overwrite choice. A different selection gives a different ID and needs a new approval, and each approval works once.

`install_approved` asks **you** through the client's approval dialog. The model supplies the plan ID. If the client cannot show a dialog, SkillForge returns a command for you to run in your own terminal:

```powershell
& "C:\path\to\SkillForge\.venv\Scripts\python.exe" "C:\path\to\SkillForge\fetch-agent\mcp_server.py" --project "C:\path\to\YourProject" approve PLAN_ID
```

After human approval, ask the coding agent to call `install_approved` again if you used the terminal. A plan created for Claude Code cannot be installed through the Codex server, or vice versa. A resource can have one SkillForge-managed installation per project. To move it to the other client, remove it through SkillForge and preview it again in the new client. Keep normal client permissions in place for commands and direct file edits.

## Safety rules

- Nothing downloaded is executed, imported or installed as a dependency.
- Every file is fetched at the pinned commit and checked against its git hash. All files are verified before the first write, and a failed write is rolled back.
- Refused: unsafe or traversing paths, symlinks, submodules, executable binaries, client configuration inside a resource (including `.agents/`, `.codex/`, `.claude/` and `.mcp.json`), links out of your project, and oversized resources (skills: 150 files, 300 KB each, 1.5 MB total; repositories: 300 files, 1 MB each, 8 MB total).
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
.\.venv\Scripts\python.exe -m pip install -r fetch-agent\requirements.txt -r fetch-agent\requirements-mcp.txt
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s fetch-agent
```

The tests simulate GitHub and verify the two skill paths and the approval flow. Live search and a build in a signed-in coding client need their own checks.
