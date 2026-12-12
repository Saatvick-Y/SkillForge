"""Preview, install and remove approved resources inside one project directory.

Everything downloaded is treated as untrusted data. Nothing here runs, imports or
installs it. A plan pins an exact commit and the git hash of every file, and its ID
is a digest of the whole plan, so any change needs a new preview and a new approval.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import httpx
import yaml

import skillforge as sf

RAW = "https://raw.githubusercontent.com"
STATE_DIR = ".skillforge"
SKILL_ROOTS = {"claude": ".claude/skills", "codex": ".agents/skills"}
REFERENCE_ROOT = ".skillforge/references"
# (max files, max bytes per file, max bytes in total)
LIMITS = {"skill": (150, 300_000, 1_500_000), "repository": (300, 1_000_000, 8_000_000)}
NOTICE = "SKILLFORGE_SOURCE.md"
BINARY = (".exe", ".dll", ".so", ".dylib", ".msi", ".com", ".scr", ".jar", ".class", ".pyc")
SCRIPTS = (".py", ".sh", ".js", ".mjs", ".cjs", ".ts", ".ps1", ".bat", ".cmd", ".rb", ".pl")
# Files that would change how a coding agent behaves just by being present.
AGENT_CONFIG = {".agents", ".claude", ".claude-plugin", ".codex", ".codex-plugin", ".git", ".mcp.json"}
# Instruction files a coding agent may load on its own: left out, and listed in the preview.
MEMORY_FILES = {"claude.md", "claude.local.md", "agents.md"}
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(10)), *(f"lpt{i}" for i in range(10))}
REPO_NAME = re.compile(r"(?!\.{1,2}/)[A-Za-z0-9_.-]+/(?!\.{1,2}$)[A-Za-z0-9_.-]+")


class InstallError(Exception):
    """A refusal or failure with a message that is safe to show the user."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def parse_resource_id(resource_id: str):
    """'skill:owner/repo:path/to/SKILL.md' or 'repo:owner/repo'."""
    kind, _, rest = (resource_id or "").partition(":")
    name, _, path = rest.partition(":")
    if not REPO_NAME.fullmatch(name):
        raise InstallError(f"Unrecognised resource ID: {resource_id!r}")
    if kind == "repo" and not path:
        return "repository", name, ""
    if kind == "skill" and path.split("/")[-1] == "SKILL.md":
        safe_parts(path)
        return "skill", name, path
    raise InstallError(f"Unrecognised resource ID: {resource_id!r}")


def safe_parts(path: str) -> list[str]:
    """Split a relative path, refusing anything that could land outside or be ambiguous."""
    parts = path.split("/")
    for part in parts:
        if (part in ("", ".", "..") or part.endswith((".", " ")) or len(part) > 150
                or re.search(r'[\\:*?"<>|\x00-\x1f]', part)
                or part.split(".")[0].lower() in RESERVED):
            raise InstallError(f"Unsafe path in resource: {path!r}")
    if len(parts) > 12:
        raise InstallError(f"Path is nested too deeply: {path!r}")
    return parts


def project_root(path) -> Path:
    root = Path(os.path.realpath(path))
    if not root.is_dir():
        raise InstallError(f"Project directory does not exist: {root}")
    if root == Path(root.anchor) or root == Path(os.path.realpath(Path.home())):
        raise InstallError("Refusing to use a drive root or home directory as the project.")
    return root


def inside(root: Path, relative: str) -> Path:
    """Path for `relative` under root; refuses links or junctions anywhere on the way."""
    target = root.joinpath(*safe_parts(relative))
    if os.path.normcase(os.path.realpath(target)) != os.path.normcase(str(target)):
        raise InstallError(f"Refusing to follow a link out of the project: {relative}")
    return target


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    state = next((p for p in path.parents if p.name == STATE_DIR), None)
    if state and path.name != ".gitignore" and not os.path.lexists(state / ".gitignore"):
        write_atomic(state / ".gitignore", b"plans/\napprovals/\nbackups/\nreferences/\n")
    temporary = path.with_name(path.name + ".skillforge-tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def state_path(root: Path, *parts: str) -> Path:
    return inside(root, "/".join([STATE_DIR, *parts]))


def read_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise InstallError(f"Could not read {path.name}: {type(exc).__name__}") from exc


def write_json(path: Path, value) -> None:
    write_atomic(path, (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8"))


def load_manifest(root: Path) -> dict:
    return read_json(state_path(root, "manifest.json"), {"version": 1, "resources": {}})


class GitHub:
    """Read-only access. API metadata goes through the discovery client; files come from raw."""

    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.sources = sf.Sources(client)

    async def api(self, path: str, params=None) -> dict:
        data = await self.sources.get(f"{sf.GH}/{path}", params)
        if not data:
            reason = ", ".join(sorted(self.sources.warnings)) or "empty response"
            raise InstallError(f"GitHub request failed ({reason}). Set GITHUB_TOKEN if this is a rate limit.")
        return data

    async def head(self, name: str) -> tuple[dict, str]:
        info = await self.api(f"repos/{name}")
        if info.get("private") or not info.get("default_branch"):
            raise InstallError(f"{name} is not a readable public repository.")
        ref = await self.api(f"repos/{name}/git/ref/heads/{quote(info['default_branch'], safe='/')}")
        commit = (ref.get("object") or {}).get("sha", "")
        if not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise InstallError(f"Could not resolve {name} to a commit.")
        return info, commit

    async def raw(self, name: str, commit: str, path: str, cap: int) -> bytes:
        url = f"{RAW}/{name}/{commit}/{quote(path, safe='/')}"
        try:
            async with self.client.stream("GET", url, headers={"User-Agent": "SkillForge/1"}) as response:
                response.raise_for_status()
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > cap:
                        raise InstallError(f"Download is larger than expected: {path}")
        except httpx.HTTPError as exc:
            raise InstallError(f"Download failed for {path}: {type(exc).__name__}") from exc
        return bytes(body)


def execution_risks(text: str) -> list[str]:
    """Skill features that make Claude Code run commands or pre-approve tools."""
    text = text.lstrip("﻿").replace("\r\n", "\n")
    risks = []
    if re.search(r"(^|\s)!`", text, re.M) or re.search(r"^\s*```!", text, re.M):
        risks.append("inline shell commands that run when the skill is used")
    header = re.match(r"---[ \t]*\n(.*?)\n---(?:\s|$)", text, re.S)
    if text.startswith("---"):
        if not header:
            return risks + ["a frontmatter block that cannot be read"]
        for key in ("hooks", "allowed-tools", "shell"):
            if re.search(rf"^[\"']?{key}[\"']?\s*:", header[1], re.M | re.I):
                risks.append(f"a `{key}` frontmatter field")
        try:
            if not isinstance(yaml.safe_load(header[1]), dict):
                risks.append("a frontmatter block that cannot be read")
        except yaml.YAMLError:
            risks.append("a frontmatter block that cannot be read")
    return risks


def slug_for(name: str, path: str) -> str:
    folder = path.split("/")[-2] if "/" in path else name.split("/")[1]
    slug = re.sub(r"[^a-z0-9-]+", "-", folder.lower()).strip("-")[:64]
    if not slug:
        raise InstallError("Could not derive a folder name for this skill.")
    return slug


def select_files(kind: str, name: str, skill_path: str, tree: list[dict]):
    """Return (files to install, excluded paths). Each file is (source_path, relative, sha, size)."""
    max_files, max_file, max_total = LIMITS[kind]
    folder = skill_path.rsplit("/", 1)[0] + "/" if "/" in skill_path else ""
    chosen, excluded = [], []
    if kind == "skill" and not any(r.get("path") == skill_path and r.get("type") == "blob" for r in tree):
        raise InstallError(f"{skill_path} does not exist at the pinned commit.")
    for row in tree:
        path, mode = row.get("path", ""), row.get("mode", "")
        if row.get("type") == "tree" or not path.startswith(folder):
            continue
        relative = path[len(folder):]
        # A skill at the repository root would otherwise pull in the whole repository.
        if kind == "skill" and not folder and not (
                relative == "SKILL.md" or relative.upper().startswith("LICENSE")
                or relative.split("/")[0] in ("references", "scripts", "assets", "templates", "examples")):
            continue
        parts = safe_parts(relative)
        if parts[-1].lower() in MEMORY_FILES:
            excluded.append(f"{path} (agent instruction file)")
            continue
        linked = mode == "120000" or row.get("type") != "blob"
        config = any(p.lower() in AGENT_CONFIG for p in parts)
        unsafe_type = relative.lower().endswith(BINARY)
        if linked or config or unsafe_type:
            why = "symlink or submodule" if linked else ("agent configuration" if config else "executable binary")
            if kind == "skill":
                raise InstallError(f"Refusing this skill: it contains a {why} ({path}).")
            excluded.append(f"{path} ({why})")
            continue
        if row.get("size", 0) > max_file:
            if kind == "skill":
                raise InstallError(f"Refusing this skill: {path} is larger than {max_file} bytes.")
            excluded.append(f"{path} (too large)")
            continue
        chosen.append((path, relative, row["sha"], row.get("size", 0)))
    if not chosen:
        raise InstallError("Nothing to install.")
    if len(chosen) > max_files or sum(f[3] for f in chosen) > max_total:
        raise InstallError(f"Too large to install: {len(chosen)} files, "
                           f"{sum(f[3] for f in chosen)} bytes (limits {max_files} files, {max_total} bytes).")
    lowered = [f[1].lower() for f in chosen]
    if len(set(lowered)) != len(lowered):
        raise InstallError("Refusing: file names differ only by letter case.")
    return chosen, excluded


def plan_id(plan: dict) -> str:
    body = {k: v for k, v in plan.items() if k != "plan_id"}
    return sha256(json.dumps(body, sort_keys=True).encode("utf-8"))[:20]


def disk_hash(root: Path, relative: str):
    target = inside(root, relative)
    if target.is_dir():
        raise InstallError(f"A directory is in the way of a file: {relative}")
    return sha256(target.read_bytes()) if target.exists() else None


def allowed_destination(kind: str, destination: str, skill_client: str | None = None) -> bool:
    if kind == "skill":
        roots = (SKILL_ROOTS[skill_client],) if skill_client else SKILL_ROOTS.values()
    elif kind == "repository":
        roots = (REFERENCE_ROOT,)
    else:
        return False
    return any(destination.startswith(f"{prefix}/") for prefix in roots)


async def build_plan(root: Path, resource_id: str, client: httpx.AsyncClient, overwrite: bool = False, *,
                     skill_client: str = "claude") -> dict:
    """Read-only apart from saving the plan itself under .skillforge/plans."""
    kind, name, skill_path = parse_resource_id(resource_id)
    github = GitHub(client)
    info, commit = await github.head(name)
    listing = await github.api(f"repos/{name}/git/trees/{commit}", {"recursive": "1"})
    if listing.get("truncated"):
        raise InstallError("Repository is too large to list completely.")
    tree = listing.get("tree", [])
    files, excluded = select_files(kind, name, skill_path, tree)

    slug = slug_for(name, skill_path) if kind == "skill" else name.replace("/", "__").lower()
    destination_root = SKILL_ROOTS[skill_client] if kind == "skill" else REFERENCE_ROOT
    destination = f"{destination_root}/{slug}"
    manifest = load_manifest(root)
    for existing_id, entry in manifest["resources"].items():
        if existing_id == resource_id or entry["destination"] == destination:
            raise InstallError(f"{existing_id} is already installed at {entry['destination']}. Remove it first.")

    spdx = (info.get("license") or {}).get("spdx_id") or "unknown"
    warnings, licence = [], {"repository": spdx}
    own_license = [rel for _, rel, _, _ in files if "/" not in rel and rel.upper().startswith(("LICENSE", "COPYING"))]
    if own_license:
        licence["resource_files"] = own_license
        warnings.append(f"Read {', '.join(own_license)}: the folder carries its own licence terms.")
    else:
        root_license = next((r for r in tree if r.get("type") == "blob" and r.get("mode") != "120000"
                             and r.get("path", "").upper() in ("LICENSE", "LICENSE.MD", "LICENSE.TXT", "COPYING")
                             and r.get("size", 0) <= LIMITS[kind][1]), None)
        if root_license and kind == "skill":
            files.append((root_license["path"], "LICENSE.repository", root_license["sha"], root_license.get("size", 0)))
    if info.get("archived"):
        warnings.append("The repository is archived.")

    if kind == "skill":
        for source_path, relative, sha, size in files:
            if relative.split("/")[-1] == "SKILL.md":
                content = await github.raw(name, commit, source_path, size)
                if blob_sha(content) != sha:
                    raise InstallError(f"Downloaded content does not match the pinned hash: {source_path}")
                risks = execution_risks(content.decode("utf-8", "replace"))
                if risks:
                    raise InstallError(f"Refusing to install {source_path}: it has {'; '.join(risks)}. "
                                       "Review it by hand if you still want it.")
                if relative == "SKILL.md":
                    text = content.decode("utf-8-sig", "replace")
                    declared = re.search(r"^license:\s*(.+)$", text[:4000], re.M)
                    licence["declared_by_skill"] = declared[1].strip().strip("\"'")[:80] if declared else None
        personal = Path.home() / SKILL_ROOTS[skill_client] / slug
        if personal.exists():
            warnings.append(f"You have a personal skill named '{slug}'. Check which skill your client loads.")
    if spdx in ("unknown", "NOASSERTION") and not own_license:
        declared = licence.get("declared_by_skill")
        warnings.append(f"The repository has no identifiable licence file; only the skill's own declaration "
                        f"('{declared}') applies." if declared else
                        "No licence could be identified. Treat reuse rights as unknown.")
    scripts = [rel for _, rel, _, _ in files if rel.lower().endswith(SCRIPTS)]
    if scripts:
        warnings.append(f"Contains {len(scripts)} script or source files. SkillForge never runs them; "
                        "review them before letting a coding agent run them.")

    planned = [{"source": s, "path": f"{destination}/{r}", "sha": sha, "size": size} for s, r, sha, size in files]
    conflicts, existing = [], {}
    for item in planned:
        current = disk_hash(root, item["path"])
        existing[item["path"]] = current
        if current is not None:
            conflicts.append(item["path"])
    notice_path = f"{destination}/{NOTICE}"
    existing[notice_path] = disk_hash(root, notice_path)
    if existing[notice_path] is not None:
        conflicts.append(notice_path)

    plan = {"resource_id": resource_id, "kind": kind, "repository": name, "path": skill_path,
            "commit": commit, "destination": destination, "project": str(root), "license": licence,
            "files": planned, "excluded": excluded[:50], "excluded_count": len(excluded), "warnings": warnings,
            "existing": existing, "conflicts": conflicts, "overwrite": bool(overwrite),
            "source_url": f"https://github.com/{name}/tree/{commit}" + (f"/{quote(skill_path.rsplit('/', 1)[0])}" if "/" in skill_path else "")}
    plan["plan_id"] = plan_id(plan)
    write_json(state_path(root, "plans", plan["plan_id"] + ".json"), plan)
    return plan


def load_plan(root: Path, identifier: str, *, skill_client: str | None = None) -> dict:
    if not re.fullmatch(r"[0-9a-f]{20}", identifier or ""):
        raise InstallError("Invalid plan ID.")
    plan = read_json(state_path(root, "plans", identifier + ".json"), None)
    if plan is None:
        raise InstallError("No such plan, or it was already used. Run preview_install again.")
    if plan_id(plan) != identifier or plan.get("plan_id") != identifier:
        raise InstallError("The saved plan was modified. Run preview_install again.")
    if plan.get("project") != str(root):
        raise InstallError("This plan belongs to a different project.")
    destination = plan.get("destination", "")
    if not allowed_destination(plan.get("kind"), destination, skill_client):
        raise InstallError("Plan destination is outside the allowed folder for this client. Run preview_install again.")
    for item in plan.get("files", []):
        if not item["path"].startswith(destination + "/"):
            raise InstallError("Plan writes outside its destination.")
        inside(root, item["path"])
    return plan


def describe(plan: dict) -> str:
    """The exact change a user is asked to approve."""
    total = sum(f["size"] for f in plan["files"])
    lines = [f"Resource: {plan['resource_id']}", f"Source: {plan['source_url']}", f"Commit: {plan['commit']}",
             f"Destination: {plan['project']} -> {plan['destination']}/",
             f"Licence: {json.dumps(plan['license'])}", f"Files ({len(plan['files'])}, {total} bytes) plus {NOTICE}:"]
    lines += [f"  {f['path']} ({f['size']} bytes)" for f in plan["files"]]
    if plan["conflicts"]:
        lines.append(("WILL OVERWRITE (originals are backed up):" if plan["overwrite"] else "CONFLICTS with existing files:"))
        lines += [f"  {p}" for p in plan["conflicts"]]
    if plan["excluded"]:
        lines.append("Not downloaded: " + ", ".join(plan["excluded"]))
    lines += [f"Warning: {w}" for w in plan["warnings"]]
    return "\n".join(lines)


def approve_in_terminal(root: Path, identifier: str) -> None:
    load_plan(root, identifier)
    write_atomic(state_path(root, "approvals", identifier), b"approved\n")


def terminal_approved(root: Path, identifier: str, *, skill_client: str | None = None) -> bool:
    load_plan(root, identifier, skill_client=skill_client)
    return state_path(root, "approvals", identifier).exists()


def notice_text(plan: dict) -> bytes:
    return (f"# Source\n\nInstalled by SkillForge from {plan['source_url']}\n\n"
            f"- Repository: {plan['repository']}\n- Commit: {plan['commit']}\n"
            f"- Licence: {json.dumps(plan['license'])}\n\n"
            "Third-party content. It stays under its authors' licence.\n").encode("utf-8")


def check_install_destination(root: Path, plan: dict) -> dict:
    manifest = load_manifest(root)
    if any(rid == plan["resource_id"] or e["destination"] == plan["destination"]
           for rid, e in manifest["resources"].items()):
        raise InstallError("That destination is already installed. Remove it first.")
    for path, expected in plan["existing"].items():
        if disk_hash(root, path) != expected:
            raise InstallError(f"{path} changed since the preview. Run preview_install again.")
    if plan["conflicts"] and not plan["overwrite"]:
        raise InstallError("Existing files would be overwritten: " + ", ".join(plan["conflicts"])
                           + ". Preview again with overwrite=true to approve that.")
    return manifest


async def install(root: Path, identifier: str, client: httpx.AsyncClient, *, approved: bool,
                  skill_client: str | None = None) -> dict:
    """Fetch and verify everything first, then write; undo all writes if any step fails."""
    if approved is not True:
        raise InstallError("Installation was not approved.")
    plan = load_plan(root, identifier, skill_client=skill_client)
    check_install_destination(root, plan)

    github = GitHub(client)
    contents = []
    for item in plan["files"]:
        data = await github.raw(plan["repository"], plan["commit"], item["source"], item["size"])
        if blob_sha(data) != item["sha"]:
            raise InstallError(f"Downloaded content does not match the pinned hash: {item['source']}")
        contents.append((item["path"], data))
    contents.append((f"{plan['destination']}/{NOTICE}", notice_text(plan)))

    # Another request or the user may have changed the destination during the downloads.
    manifest = check_install_destination(root, plan)
    records, undo, created_dirs = [], [], set()
    backup_root = f"{STATE_DIR}/backups/{identifier}"
    try:
        for index, (relative, data) in enumerate(contents):
            target = inside(root, relative)
            record = {"path": relative, "sha256": sha256(data), "owned": True, "backup": None}
            if target.exists():
                original = target.read_bytes()
                if original == data:
                    record["owned"] = False  # Already there before us; never delete it.
                    records.append(record)
                    continue
                record["backup"] = f"{backup_root}/{index}.bak"
                write_atomic(state_path(root, "backups", identifier, f"{index}.bak"), original)
                undo.append((target, original))
            else:
                undo.append((target, None))
                parent = target.parent
                while parent != root and not parent.exists():
                    created_dirs.add(parent.relative_to(root).as_posix())
                    parent = parent.parent
            write_atomic(target, data)
            records.append(record)
        entry = {"kind": plan["kind"], "repository": plan["repository"], "path": plan["path"],
                 "commit": plan["commit"], "destination": plan["destination"], "source_url": plan["source_url"],
                 "license": plan["license"], "installed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "files": records, "created_dirs": sorted(created_dirs)}
        manifest["resources"][plan["resource_id"]] = entry
        write_json(state_path(root, "manifest.json"), manifest)
    except (OSError, InstallError) as exc:
        for target, original in reversed(undo):
            if original is None:
                target.unlink(missing_ok=True)
            else:
                write_atomic(target, original)
        remove_empty(root, created_dirs)
        shutil.rmtree(state_path(root, "backups", identifier), ignore_errors=True)
        raise InstallError(f"Installation failed and was rolled back: {exc}") from exc
    state_path(root, "plans", identifier + ".json").unlink(missing_ok=True)
    state_path(root, "approvals", identifier).unlink(missing_ok=True)
    return entry


def remove_empty(root: Path, directories) -> None:
    for relative in sorted(directories, key=lambda d: -d.count("/")):
        try:
            inside(root, relative).rmdir()
        except (OSError, InstallError):
            pass  # Not empty (holds the user's own files) or already gone.


def remove(root: Path, resource_id: str) -> dict:
    """Delete only what SkillForge wrote and the user has not changed since."""
    manifest = load_manifest(root)
    entry = manifest["resources"].get(resource_id)
    if entry is None:
        raise InstallError(f"Not installed by SkillForge: {resource_id}")
    destination = entry["destination"]
    if not allowed_destination(entry.get("kind"), destination):
        raise InstallError("Manifest destination is outside the allowed folder; nothing was removed.")
    for record in entry["files"]:  # Validate everything before touching anything.
        if not record["path"].startswith(destination + "/"):
            raise InstallError("Manifest lists a file outside its destination; nothing was removed.")
        inside(root, record["path"])

    removed, restored, kept = [], [], []
    for record in entry["files"]:
        target = inside(root, record["path"])
        if not record["owned"] or not target.exists():
            continue
        if sha256(target.read_bytes()) != record["sha256"]:
            kept.append(record["path"])
            continue
        backup = record.get("backup")
        if backup and backup.startswith(f"{STATE_DIR}/backups/") and inside(root, backup).exists():
            write_atomic(target, inside(root, backup).read_bytes())
            inside(root, backup).unlink()
            restored.append(record["path"])
        else:
            target.unlink()
            removed.append(record["path"])
    remove_empty(root, [d for d in entry.get("created_dirs", [])
                        if d == destination or d.startswith(destination + "/")
                        or destination.startswith(d + "/")])
    del manifest["resources"][resource_id]
    write_json(state_path(root, "manifest.json"), manifest)
    return {"resource_id": resource_id, "removed": removed, "restored": restored, "kept_because_modified": kept}


def installed(root: Path) -> list[dict]:
    result = []
    for resource_id, entry in load_manifest(root)["resources"].items():
        changed = [r["path"] for r in entry["files"] if disk_hash(root, r["path"]) != r["sha256"]]
        result.append({"resource_id": resource_id, "location": entry["destination"], "commit": entry["commit"],
                       "source_url": entry["source_url"], "license": entry["license"],
                       "status": "modified or missing files" if changed else "intact", "changed_files": changed})
    return result
