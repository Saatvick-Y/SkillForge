"""Offer at most one skill and one repo, and remember decisions per project."""

import re
import secrets
from pathlib import Path

import httpx

import installer
import project


def resource_key(resource_id: str) -> str:
    kind, repo, path = installer.parse_resource_id(resource_id)
    return f"skill:{repo.lower()}:{path}" if kind == "skill" else f"repo:{repo.lower()}"


def rejected_resources(root: Path) -> set[str]:
    return set(installer.read_json(installer.state_path(root, "approvals", "rejected.json"), []))


def reject_resources(root: Path, resource_ids: list[str]) -> None:
    rejected = rejected_resources(root) | {resource_key(rid) for rid in resource_ids}
    installer.write_json(installer.state_path(root, "approvals", "rejected.json"), sorted(rejected))


def check_not_rejected(root: Path, resource_id: str) -> None:
    if resource_key(resource_id) in rejected_resources(root):
        raise installer.InstallError("You rejected this resource for this project. It will not be offered again.")


def offer_path(root: Path, offer_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{24}", offer_id or ""):
        raise installer.InstallError("Invalid offer ID.")
    return installer.state_path(root, "plans", "offers", offer_id + ".json")


def describe_choice(plan: dict, stars: int) -> dict:
    return {"plan_id": plan["plan_id"], "resource_id": plan["resource_id"],
            "source_url": plan["source_url"], "commit": plan["commit"],
            "destination": plan["destination"], "license": plan["license"], "stars": stars,
            "file_count": len(plan["files"]), "excluded_count": plan.get("excluded_count", len(plan["excluded"]))}


async def prepare(root: Path, results: dict, kind: str, client: httpx.AsyncClient, skill_client: str) -> dict:
    rejected = rejected_resources(root)
    installed = {resource_key(rid) for rid in installer.load_manifest(root)["resources"]}
    selected = {}
    unavailable = []
    for category, field in (("skill", "skills"), ("repository", "repositories")):
        if kind not in (category, "both"):
            continue
        # Python's stable sort preserves the discovery engine's relevance order on ties.
        for candidate in sorted(results[field], key=lambda item: -(item.get("stars") or 0)):
            resource_id = candidate["resource_id"]
            key = resource_key(resource_id)
            if key in rejected:
                continue
            if key in installed:
                unavailable.append({"resource_id": resource_id, "reason": "Already added to this project."})
                break
            try:
                plan = await installer.build_plan(root, resource_id, client, skill_client=skill_client)
                if plan["conflicts"]:
                    raise installer.InstallError("Existing files would have to be replaced.")
            except installer.InstallError as exc:
                unavailable.append({"resource_id": resource_id, "reason": str(exc)})
                continue
            selected[category] = describe_choice(plan, candidate.get("stars") or 0)
            break
    result = {"discovery_status": results["status"], "source_notes": results.get("source_notes"),
              "choices": selected, "unavailable": unavailable}
    if selected:
        offer_id = secrets.token_hex(12)
        installer.write_json(offer_path(root, offer_id), {"project": str(root), "client": skill_client,
                                                         "choices": selected})
        result["offer_id"] = offer_id
    return result


def load(root: Path, offer_id: str, skill_client: str | None = None) -> tuple[dict, dict]:
    offer = installer.read_json(offer_path(root, offer_id), None)
    if offer is None or offer.get("project") != str(root):
        raise installer.InstallError("This offer is unavailable or was already answered.")
    if skill_client and offer["client"] != skill_client:
        raise installer.InstallError("This offer belongs to another coding client.")
    plans = {}
    for category, choice in offer["choices"].items():
        plan = installer.load_plan(root, choice["plan_id"], skill_client=offer["client"])
        if plan["kind"] != category or choice != describe_choice(plan, choice["stars"]):
            raise installer.InstallError("The offer no longer matches its preview.")
        check_not_rejected(root, plan["resource_id"])
        plans[category] = plan
    return offer, plans


def describe(offer: dict) -> str:
    lines = ["Choose what SkillForge should add. Unchecked items will be skipped in this project from now on."]
    for category, choice in offer["choices"].items():
        label = "Install skill" if category == "skill" else "Pull repository source"
        lines.extend([
            "",
            f"{label}: {choice['resource_id']} ({choice['stars']:,} source repository stars)",
            f"Source: {choice['source_url']}",
            f"Destination: {choice['destination']}/",
            f"Files: {choice['file_count']} planned; {choice['excluded_count']} excluded",
            f"Repository licence: {choice['license']['repository']}",
        ])
    lines.append("\nSkillForge will copy the approved files without running them.")
    return "\n".join(lines)


async def complete(root: Path, offer_id: str, selected: set[str] | None, client: httpx.AsyncClient,
                   skill_client: str | None = None) -> dict:
    offer, plans = load(root, offer_id, skill_client)
    # A cancelled dialog is not a decision about the resources.
    if selected is None:
        offer_path(root, offer_id).unlink(missing_ok=True)
        return {"status": "cancelled", "added": [], "rejected": []}
    try:
        offer_path(root, offer_id).unlink()
    except FileNotFoundError as exc:
        raise installer.InstallError("This offer was already answered.") from exc
    declined = [plan["resource_id"] for category, plan in plans.items() if category not in selected]
    if declined:
        reject_resources(root, declined)
    added, failed = [], []
    for category, plan in plans.items():
        if category not in selected:
            continue
        resource_id = plan["resource_id"]
        try:
            check_not_rejected(root, resource_id)
            entry = await installer.install(root, plan["plan_id"], client, approved=True, skill_client=offer["client"])
        except installer.InstallError as exc:
            failed.append({"resource_id": resource_id, "reason": str(exc)})
        else:
            added.append({"resource_id": resource_id, "path": entry["destination"], "commit": entry["commit"]})
    report = {"status": ("partial" if added else "failed") if failed else ("added" if added else "rejected"),
              "added": added, "rejected": declined, "failed": failed}
    if added:
        try:
            handoff = await project.create_handoff(root, [], client, skill_client=offer["client"])
            report["handoff"] = handoff["saved_to"]
        except installer.InstallError as exc:
            report["handoff_error"] = str(exc)
    return report
