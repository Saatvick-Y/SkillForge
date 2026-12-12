"""Read-only discovery from GitHub with optional skills.sh catalog expansion."""
from __future__ import annotations

import asyncio
import base64
import math
import os
import re
import time
from collections import OrderedDict
from datetime import datetime, timezone
from urllib.parse import quote

import httpx
import yaml

GH = "https://api.github.com"
CATALOG = "https://skills.sh/api/v1/skills/search"
COLLECTIONS = ("anthropics/skills", "openai/skills", "vercel-labs/agent-skills")
LANGUAGES = ("python", "typescript", "javascript", "rust", "go", "java", "kotlin", "swift")
PERMISSIVE = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC"}
AGENT_ADDRESS = re.compile(r"agent1[023456789acdefghjklmnpqrstuvwxyz]{59}")
STOP = set("""a an and are as at be best build building c can code codex claude could development
developer do for from find github give how i in into is it its me my need of on one or our please
project projects repo repos repositories same skills skill some task that the their them to tool tools
use using want we which will with work would app application agent agents only prefer must
license licensed permissive offline local laptop desktop gb ram open source lightweight running run
powered ai ai-powered based no without require requires free under budget and processing process
answer questions software assistant something makes help get recommend compatible should machine
please limit have has macos windows linux best better suitable table tables
resource resources using licensed create make write implement add new simple basic so""".split())
CACHE = OrderedDict()
ALIASES = {"pdfs":"pdf", "extracting":"extraction", "extract":"extraction", "testing":"test",
           "spreadsheets":"spreadsheet", "slides":"presentation"}
RELATED = {"pdf":{"pypdf","pdfplumber","pymupdf"}, "spreadsheet":{"xlsx","excel"},
           "presentation":{"pptx","slides"}, "browser":{"playwright","puppeteer"},
           "test":{"testing","playwright"}, "ocr":{"tesseract"}}
# Looser domain words. Used only to find and rank skills, and reported as "related".
SKILL_HINTS = {"pygame":{"game","games"}, "platformer":{"game","games"}, "game":{"games"},
               "website":{"web","frontend"}, "portfolio":{"web","frontend"}, "react":{"frontend"}}
FRAMEWORKS = ("pygame","phaser","godot","unity","react","nextjs","vue","svelte","angular",
              "django","flask","fastapi","express","tailwind","electron","flutter")
# Qualities rank results but should not be the words GitHub is searched for.
QUALIFIERS = {"responsive","accessible","accessibility","modern","portable"}
# Mobile-only libraries whose names collide with web vocabulary ("navigation").
MOBILE_ONLY = re.compile(r"\breact[ -](?:native|navigation)\b|\bexpo\b", re.I)
WEB_TERMS = {"website","web","portfolio"}
MOBILE_TERMS = {"mobile","native","android","ios","expo"}
# A skill nobody has filled in yet is not a recommendation.
UNFILLED = re.compile(r"\(yours to write\b|^\s*fill this in\b", re.I | re.M)
LICENSE_IDS = {x.lower(): x for x in (*PERMISSIVE, "GPL-2.0", "GPL-3.0", "LGPL-3.0",
                                      "AGPL-3.0", "MPL-2.0", "CC0-1.0", "Unlicense")}


def words(text):
    return [ALIASES.get(w, w) for w in re.findall(r"[a-z][a-z0-9+#-]*", text.lower())]


def requirements(prompt, constraints=None):
    tokens = [w.removesuffix("-licensed") for w in words(prompt)]
    languages = [x for x in LANGUAGES if x in tokens]
    licenses = [x for x in sorted(PERMISSIVE) if re.search(r"\b"+re.escape(x)+r"\b", prompt, re.I)]
    omit = STOP | set(LANGUAGES) | set(words(" ".join(licenses)))
    # ASI:One may forward the routing address as part of the task text.
    terms = list(dict.fromkeys(
        w for w in tokens if w not in omit and len(w) > 1 and not AGENT_ADDRESS.fullmatch(w)
    ))
    terms = order_terms(terms)
    strict = re.search(r"\bonly\b|\bmust\b|\brequir(?:e|ed)\b|-licensed\b",prompt,re.I)
    req = {"terms":terms, "languages":languages, "licenses":licenses,
            "strict_license":bool(strict and licenses),
            "permissive":"permissive" in tokens,
            "offline":bool({"offline","local"} & set(tokens)),
            "ram":next(iter(re.findall(r"\b\d+\s*GB(?:\s*RAM)?\b",prompt,re.I)), ""),
            "platforms":[p for p in ("windows","linux","macos","codex","claude code") if p in prompt.lower()]}
    return apply_constraints(req, constraints) if constraints else req


def order_terms(terms):
    def priority(word):
        if word in FRAMEWORKS:
            return 0
        if word in RELATED:
            return 1
        return 3 if word in QUALIFIERS else 2
    return sorted(terms, key=priority)[:8]


def apply_constraints(req, constraints):
    """Explicit constraints replace whatever keyword detection found for the same field."""
    if "languages" in constraints:
        req["languages"] = [x.lower() for x in constraints["languages"]]
        req["terms"] = [t for t in req["terms"] if t not in req["languages"]]
    if constraints.get("frameworks"):
        extra = [w for f in constraints["frameworks"] for w in words(f) if len(w) > 1]
        req["terms"] = order_terms(list(dict.fromkeys([*extra, *req["terms"]])))
    if "licenses" in constraints:
        req["licenses"] = [LICENSE_IDS.get(x.lower(), x) for x in constraints["licenses"]]
        req["strict_license"] = bool(req["licenses"])
        omit = set(words(" ".join(req["licenses"])))
        req["terms"] = [t for t in req["terms"] if t not in omit]
    if "platforms" in constraints:
        req["platforms"] = [x.lower() for x in constraints["platforms"]]
    if "offline" in constraints:
        req["offline"] = bool(constraints["offline"])
    if "hardware" in constraints:
        req["ram"] = constraints["hardware"] or ""
    return req


def matches(text, terms):
    tokens = set(words(text))
    return [t for t in terms if ({t} | RELATED.get(t,set())) & tokens]


def related_matches(text, terms):
    tokens = set(words(text))
    return [t for t in terms if SKILL_HINTS.get(t,set()) & tokens]


def rank(item, req):
    hits = matches(item["search"],req["terms"])
    related = [t for t in related_matches(item["search"],req["terms"]) if t not in hits] if "source" in item else []
    if not hits and not related:
        return None
    terms = set(req["terms"])
    if WEB_TERMS & terms and not MOBILE_TERMS & terms and MOBILE_ONLY.search(item["search"]):
        return None
    lic = item["license"]
    if req["strict_license"] and lic not in req["licenses"]:
        return None
    score = 12 * len(hits) + (4 if related else 0)
    reasons = [", ".join(hits)] if hits else []
    if related:
        reasons.append("related to "+", ".join(related))
    score += min(10, int(3 * math.log10(1 + max(0, item.get("stars") or 0))))
    if item["language"].lower() in req["languages"]:
        score += 10
        reasons.append(item["language"])
    if lic in req["licenses"] or (req["permissive"] and lic in PERMISSIVE):
        score += 12
    elif lic in PERMISSIVE:
        score += 3
    if req["offline"] and re.search(r"\boffline\b|\blocal.first\b",item["search"],re.I):
        score += 6
        reasons.append("mentions offline/local use")
    score += 3 * len(matches(item["search"],req["platforms"]))
    try:
        age = (datetime.now(timezone.utc)-datetime.fromisoformat(item["pushed"].replace("Z","+00:00"))).days
        score += 6 if age < 180 else (2 if age < 730 else -4)
    except ValueError:
        pass
    return dict(item,score=score,reasons=reasons)


class Sources:
    def __init__(self, client):
        self.client = client
        self.slots = asyncio.Semaphore(6)
        self.warnings = set()
        self.calls = 0
        self.hits = 0

    async def get(self,url,params=None):
        gh = url.startswith(GH+"/")
        host = "GitHub" if gh else "skills.sh"
        key = (url,tuple(sorted((params or {}).items())))
        cached = CACHE.get(key)
        if cached and cached[0] > time.monotonic():
            self.hits += 1
            return cached[1]
        headers = {"User-Agent":"SkillForge/1", "Accept":"application/json"}
        token = os.getenv("GITHUB_TOKEN" if gh else "VERCEL_OIDC_TOKEN")
        if token:
            headers["Authorization"] = "Bearer "+token
        try:
            async with self.slots, asyncio.timeout(3.5):
                self.calls += 1
                async with self.client.stream("GET",url,params=params,headers=headers) as response:
                    response.raise_for_status()
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body)>2_000_000:
                            raise ValueError("oversize")
                import json
                value = json.loads(body)
            if not isinstance(value,dict):
                raise ValueError("expected object")
            CACHE[key] = time.monotonic()+120, value
            CACHE.move_to_end(key)
            while len(CACHE)>64:
                CACHE.popitem(last=False)
            return value
        except httpx.HTTPStatusError as exc:
            self.warnings.add(f"{host} HTTP {exc.response.status_code}")
        except (TimeoutError,httpx.HTTPError,ValueError) as exc:
            self.warnings.add(f"{host} {type(exc).__name__}")
        return {}


def repo_item(row):
    return {"name":row["full_name"],"url":row["html_url"],"language":row.get("language") or "",
            "license":(row.get("license") or {}).get("spdx_id") or "unknown",
            "pushed":row.get("pushed_at") or "", "description":row.get("description") or "",
            "stars":row.get("stargazers_count") or 0,
            "search":" ".join([row["full_name"].replace("/"," "),row.get("description") or "",
                               *row.get("topics",[])]).replace("-"," ")}


async def discover(prompt, constraints=None):
    start = time.monotonic()
    req = requirements(prompt, constraints)
    repos, skills = {}, {}
    model = "SkillForge rules"
    if not req["terms"]:
        return {"text":"What should the resources help you do? For example, extract tables from PDFs.",
                "model":model,"status":"needs_task","latency_ms":0,"repositories":[],"skills":[]}
    async with httpx.AsyncClient(timeout=3.5) as client:
        src = Sources(client)
        topic = req["terms"][0]
        query = " ".join(req["terms"][:2])
        lang = req["languages"]
        only = req["licenses"][0].lower() if req["strict_license"] and len(req["licenses"]) == 1 else ""
        async def projects(q):
            if only:
                q += " license:" + only
            data = await src.get(GH+"/search/repositories",{"q":q+" archived:false","per_page":15})
            for row in data.get("items",[]):
                if not row.get("private") and not row.get("archived"):
                    item = rank(repo_item(row),req)
                    if item:
                        repos[item["name"]] = item

        async def collection(name, wanted="", metadata=None):
            if not re.fullmatch(r"[\w.-]+/[\w.-]+",name):
                return
            info = metadata or await src.get(f"{GH}/repos/{name}")
            if not info.get("default_branch") or info.get("private") or info.get("archived"):
                return
            branch = quote(info["default_branch"],safe="")
            tree = await src.get(f"{GH}/repos/{name}/git/trees/{branch}",{"recursive":"1"})
            candidates = []
            licensed_folders = {r.get("path","").rsplit("/",1)[0] for r in tree.get("tree",[])
                                if "/" in r.get("path","") and r["path"].rsplit("/",1)[1].upper().startswith("LICENSE")}
            for row in tree.get("tree",[]):
                path = row.get("path","")
                if row.get("type") != "blob" or path.split("/")[-1] != "SKILL.md" or row.get("size",0)>120000:
                    continue
                folder = path.split("/")[-2] if "/" in path else name.split("/")[-1]
                label = folder.replace("-"," ")
                if WEB_TERMS & set(req["terms"]) and not MOBILE_TERMS & set(req["terms"]) and MOBILE_ONLY.search(label):
                    continue  # Do not spend a fetch slot on a mobile skill for a website.
                hits = matches(label,req["terms"])
                related = related_matches(label,req["terms"])
                if hits or related or (wanted and folder == wanted):
                    candidates.append((-2*len(hits)-len(related),path,row["sha"]))
            for _,path,sha in sorted(candidates)[:2]:
                blob = await src.get(f"{GH}/repos/{name}/git/blobs/{sha}")
                try:
                    doc = base64.b64decode(blob.get("content","")).decode("utf-8-sig")
                    header = re.match(r"^---\s*\n(.{1,16000}?)\n---(?:\s|$)",doc,re.S)
                    meta = yaml.safe_load(header[1]) if header else None
                    if UNFILLED.search(doc):
                        continue
                except (ValueError,UnicodeError,yaml.YAMLError):
                    continue
                if not isinstance(meta,dict) or not all(isinstance(meta.get(k),str) and meta[k].strip() for k in ("name","description")):
                    continue
                item = repo_item(info)
                declared = meta.get("license")
                own_file = path.rsplit("/",1)[0] in licensed_folders if "/" in path else False
                if declared:
                    lic, basis = str(declared)[:80], "declared by the skill"
                elif item["license"] not in ("unknown","NOASSERTION") and not own_file:
                    lic, basis = item["license"], "repository license"
                else:
                    lic, basis = "see repository/file terms", "unverified"
                item.update(name=meta["name"],source=name,path=path,
                            url=f"https://github.com/{name}/blob/{branch}/{quote(path,safe='/')}",
                            description=meta["description"],license=lic,license_basis=basis,
                            language="",search=" ".join([meta["name"].replace("-"," "),meta["description"],
                                                         str(meta.get("compatibility",""))]))
                item = rank(item,req)
                if item:
                    skills[item["url"]] = item

        async def other_collections():
            if os.getenv("VERCEL_OIDC_TOKEN"):
                data = await src.get(CATALOG,{"q":query,"limit":3})
                jobs = [collection(s.get("source",""),s.get("slug","")) for s in data.get("data",[]) if s.get("sourceType")=="github"]
            else:
                data = await src.get(GH+"/search/repositories",{"q":f"{topic} agent-skills archived:false","per_page":2})
                jobs = [collection(row["full_name"],metadata=row) for row in data.get("items",[]) if row["full_name"] not in COLLECTIONS]
            await asyncio.gather(*jobs)
        jobs = [projects(query+(" language:"+lang[0] if lang else "")),other_collections(),*(collection(n) for n in COLLECTIONS)]
        broad = topic + (" language:"+lang[0] if lang else "")
        if topic != query:
            jobs.append(projects(broad))
        try:
            async with asyncio.timeout(11.5):
                await asyncio.gather(*jobs)
        except TimeoutError:
            src.warnings.add("discovery deadline")
    def top(items):
        return sorted(items.values(),key=lambda r:(-r["score"],r["name"],r["url"]))[:3]
    repo_list, skill_list = top(repos), top(skills)
    preferences = [*req["languages"], *req["licenses"], *req["platforms"], req["ram"],
                   "offline" if req["offline"] else "", "permissive license" if req["permissive"] else ""]
    lines = ["**Looking for** " + ", ".join(req["terms"][:4]) +
             (" · " + ", ".join(filter(None,preferences)) if any(preferences) else "")]
    for title,items in (("Repositories",repo_list),("Agent skills",skill_list)):
        lines.append("**"+title+"**")
        for item in items:
            desc = " ".join(item["description"].split())[:130]
            label = f"{item['source']} / {item['name']}" if "source" in item else item["name"]
            lines.append(f"- [{label}]({item['url']}) — {desc} (matches {', '.join(item['reasons'])}, {item['license']}, pushed {item['pushed'][:10] or 'unknown'}).")
        if not items:
            lines.append("No verified match returned.")
    checks = [*req["platforms"],req["ram"],"offline operation" if req["offline"] else ""]
    if any(checks):
        lines.append("Confirm before use: "+", ".join(c for c in checks if c)+".")
    if src.warnings:
        lines.append("Source limits: "+", ".join(sorted(src.warnings))+".")
    status = ("partial" if src.warnings or not (repos and skills) else "completed") if (repos or skills) else ("source_error" if src.warnings else "no_matches")
    return {"text":"\n\n".join(lines),"model":model,"status":status,"requirements":req,"latency_ms":round((time.monotonic()-start)*1000),
            "repositories":repo_list,"skills":skill_list,"network_requests":src.calls,"cache_hits":src.hits}

