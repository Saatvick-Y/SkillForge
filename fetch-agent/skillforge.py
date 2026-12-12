"""Read-only discovery from GitHub with optional skills.sh catalog expansion."""
from __future__ import annotations

import asyncio
import base64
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
STOP = set("""a an and are as at be best build building c can code codex claude could development
developer do for from find github give how i in into is it its me my need of on one or our please
project projects repo repos repositories same skills skill some task that the their them to tool tools
use using want we which will with work would app application agent agents only prefer must
license licensed permissive offline local laptop desktop gb ram open source lightweight running run
powered ai ai-powered based no without require requires free under budget and processing process
answer questions software assistant something makes help get recommend compatible should machine
please limit have has macos windows linux best better suitable table tables""".split())
CACHE = OrderedDict()
ALIASES = {"pdfs":"pdf", "extracting":"extraction", "extract":"extraction", "testing":"test",
           "spreadsheets":"spreadsheet", "slides":"presentation"}
RELATED = {"pdf":{"pypdf","pdfplumber","pymupdf"}, "spreadsheet":{"xlsx","excel"},
           "presentation":{"pptx","slides"}, "browser":{"playwright","puppeteer"},
           "test":{"testing","playwright"}, "ocr":{"tesseract"}}


def words(text):
    return [ALIASES.get(w, w) for w in re.findall(r"[a-z][a-z0-9+#-]*", text.lower())]


def requirements(prompt):
    tokens = words(prompt)
    languages = [x for x in LANGUAGES if x in tokens]
    licenses = [x for x in sorted(PERMISSIVE) if re.search(r"\b"+re.escape(x)+r"\b", prompt, re.I)]
    omit = STOP | set(LANGUAGES) | set(words(" ".join(licenses)))
    terms = list(dict.fromkeys(w for w in tokens if w not in omit and len(w) > 1))
    terms = sorted(terms, key=lambda word: word not in RELATED)[:8]
    return {"terms":terms, "languages":languages, "licenses":licenses,
            "strict_license":bool(re.search(r"\bonly\b|\bmust\b|\brequir(?:e|ed)\b",prompt,re.I) and licenses),
            "permissive":"permissive" in tokens,
            "offline":bool({"offline","local"} & set(tokens)),
            "ram":next(iter(re.findall(r"\b\d+\s*GB(?:\s*RAM)?\b",prompt,re.I)), ""),
            "platforms":[p for p in ("windows","linux","macos","codex","claude code") if p in prompt.lower()]}


def matches(text, terms):
    tokens = set(words(text))
    return [t for t in terms if ({t} | RELATED.get(t,set())) & tokens]


def rank(item, req):
    hits = matches(item["search"],req["terms"])
    if not hits:
        return None
    lic = item["license"]
    if req["strict_license"] and lic not in req["licenses"]:
        return None
    score = 12 * len(hits)
    reasons = [", ".join(hits)]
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
            "search":" ".join([row["full_name"].replace("/"," "),row.get("description") or "",
                               *row.get("topics",[])]).replace("-"," ")}


async def discover(prompt):
    start = time.monotonic()
    req = requirements(prompt)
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
        async def projects(q):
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
            for row in tree.get("tree",[]):
                path = row.get("path","")
                if row.get("type") != "blob" or path.split("/")[-1] != "SKILL.md" or row.get("size",0)>120000:
                    continue
                folder = path.split("/")[-2] if "/" in path else name.split("/")[-1]
                hits = matches(folder.replace("-"," "),req["terms"])
                if hits or (wanted and folder == wanted):
                    candidates.append((-len(hits),path,row["sha"]))
            for _,path,sha in sorted(candidates)[:2]:
                blob = await src.get(f"{GH}/repos/{name}/git/blobs/{sha}")
                try:
                    doc = base64.b64decode(blob.get("content","")).decode("utf-8-sig")
                    header = re.match(r"^---\s*\n(.{1,16000}?)\n---(?:\s|$)",doc,re.S)
                    meta = yaml.safe_load(header[1]) if header else None
                except (ValueError,UnicodeError,yaml.YAMLError):
                    continue
                if not isinstance(meta,dict) or not all(isinstance(meta.get(k),str) and meta[k].strip() for k in ("name","description")):
                    continue
                item = repo_item(info)
                item.update(name=meta["name"],source=name,path=path,
                            url=f"https://github.com/{name}/blob/{branch}/{quote(path,safe='/')}",
                            description=meta["description"],license=str(meta.get("license") or "see repository/file terms")[:80],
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

