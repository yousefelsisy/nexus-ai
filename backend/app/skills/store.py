"""GitHub Agent Skills store: unauthenticated discovery, cached + vetted preview.

Discovery never installs anything. It searches public repositories that are
tagged as Agent/Claude skills (or mention SKILL.md), scans the top repos'
git trees for SKILL.md files, and previews each file through the same
vetting rules used at install time. Installation stays an explicit admin
click through the existing marketplace install endpoint.

No GitHub token is required or accepted. Unauthenticated GitHub limits are
tight (search ~10/min, core ~60/hour), so results are cached in memory and
a stale copy is served when GitHub rate-limits or is unreachable.
"""

import asyncio
import re
import time
from datetime import UTC, datetime

import httpx

from app.errors import ProviderUnavailableError, RateLimitedError
from app.netenv import proxy_kwargs
from app.skills.service import parse_skill_md
from app.skills.vetting import vet_skill

GITHUB_API = "https://api.github.com"
RAW_BASE = "https://raw.githubusercontent.com"
CACHE_TTL_SECONDS = 900  # 15 minutes fresh
STALE_TTL_SECONDS = 6 * 3600  # serve stale up to 6h on rate-limit/outage
MAX_REPOS_SCANNED = 15
MAX_SKILLS_PER_REPO = 8
MAX_SKILLS = 60
MAX_SKILL_BYTES = 1_000_000
SORTS = {"stars", "updated", "forks"}

_cache: dict[tuple[str, str], tuple[float, dict]] = {}
_locks: dict[tuple[str, str], asyncio.Lock] = {}

_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9_.-]+$")
_SAFE_PATH = re.compile(r"^[A-Za-z0-9_./-]+$")


def clear_store_cache() -> None:
    """Test hook / manual invalidation."""
    _cache.clear()
    _locks.clear()


def _clean_query(q: str) -> str:
    # Keep user terms, drop GitHub search qualifiers/operators that could
    # widen the scan beyond skills (repo:, org:, NOT, parentheses...).
    terms = re.findall(r"[\w\u0600-\u06FF][\w\u0600-\u06FF-]*", q or "")
    return " ".join(terms[:8])[:120]


def _search_queries(q: str) -> list[str]:
    # GitHub repository search does not support OR between topic qualifiers
    # (it returns zero), so scan the two main skill topics and merge.
    terms = _clean_query(q)
    return [f"{terms} topic:{topic}".strip() for topic in ("agent-skills", "claude-skills")]


def _headers() -> dict:
    return {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "NEXUS-AI-skills-store",
    }


def _rate_info(response: httpx.Response | None) -> dict:
    if response is None:
        return {"remaining": None, "reset_at": None}
    remaining = response.headers.get("x-ratelimit-remaining")
    reset = response.headers.get("x-ratelimit-reset")
    return {
        "remaining": int(remaining) if remaining and remaining.isdigit() else None,
        "reset_at": (
            datetime.fromtimestamp(int(reset), UTC).isoformat() if reset and reset.isdigit() else None
        ),
    }


class _GitHubRateLimited(Exception):
    def __init__(self, response: httpx.Response):
        self.response = response


async def _get_json(client: httpx.AsyncClient, url: str, params: dict | None = None):
    response = await client.get(url, params=params, headers=_headers())
    if response.status_code in (403, 429) and (
        response.headers.get("x-ratelimit-remaining") == "0" or response.status_code == 429
    ):
        raise _GitHubRateLimited(response)
    if response.status_code != 200:
        raise ProviderUnavailableError(f"GitHub scan failed ({response.status_code}); try again shortly")
    return response.json(), response


def _client() -> httpx.AsyncClient:
    # Respect an explicitly configured OS proxy (corporate networks) without
    # trusting the rest of the environment; direct otherwise.
    return httpx.AsyncClient(
        timeout=25,
        follow_redirects=False,
        **proxy_kwargs(GITHUB_API),
    )


def _flatten_jsdelivr(files: list, prefix: str = "") -> list[str]:
    paths = []
    for entry in files or []:
        name = str(entry.get("name") or "")
        path = f"{prefix}{name}"
        if entry.get("type") == "directory":
            paths.extend(_flatten_jsdelivr(entry.get("files") or [], f"{path}/"))
        elif name.lower() == "skill.md":
            paths.append(path)
    return paths


async def _skill_paths(client: httpx.AsyncClient, repo: dict) -> list[str]:
    owner = (repo.get("owner") or {}).get("login") or ""
    name = repo.get("name") or ""
    branch = repo.get("default_branch") or "main"
    if not (_SAFE_SEGMENT.match(owner) and _SAFE_SEGMENT.match(name) and _SAFE_PATH.match(branch)):
        return []
    paths: list[str] = []
    # jsDelivr's public file listing mirrors the repo tree without spending
    # the tight unauthenticated GitHub core rate limit (60/hour, shared on
    # NAT/proxy IPs). Fall back to the GitHub tree API when it has no data.
    try:
        response = await client.get(
            f"https://data.jsdelivr.com/v1/packages/gh/{owner}/{name}@{branch}",
            headers=_headers(),
        )
        if response.status_code == 200:
            paths = _flatten_jsdelivr(response.json().get("files") or [])
    except Exception:
        paths = []
    if not paths:
        try:
            data, _ = await _get_json(
                client,
                f"{GITHUB_API}/repos/{owner}/{name}/git/trees/{branch}",
                params={"recursive": "1"},
            )
            paths = [
                item["path"]
                for item in data.get("tree", [])
                if item.get("type") == "blob"
                and str(item.get("path", "")).lower().endswith("skill.md")
            ]
        except _GitHubRateLimited:
            raise
        except Exception:
            return []
    paths = [p for p in paths if _SAFE_PATH.match(p) and ".." not in p]
    # Prefer shallow, clearly-a-skill paths over test fixtures/examples.
    def rank(path: str):
        low = path.lower()
        penalty = 2 if any(x in low for x in ("test", "fixture", "example", "template")) else 0
        return (penalty, path.count("/"), path)

    return sorted(paths, key=rank)[:MAX_SKILLS_PER_REPO]


async def _preview(
    client: httpx.AsyncClient, semaphore: asyncio.Semaphore, item: dict
) -> dict:
    """Fetch SKILL.md (raw, not API-rate-limited) for description + vetting."""
    async with semaphore:
        try:
            async with client.stream("GET", item["raw_url"], headers=_headers()) as response:
                if response.status_code != 200:
                    return item
                chunks, total = [], 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > MAX_SKILL_BYTES:
                        item["vetting_status"] = "blocked"
                        item["vetting_findings"] = ["skill-too-large"]
                        return item
                    chunks.append(chunk)
            text = b"".join(chunks).decode("utf-8", "replace")
        except httpx.HTTPError:
            return item
    slug, display, desc, instructions = parse_skill_md(text)
    report = vet_skill(" ".join([display or "", desc or "", instructions or ""]))
    item["name"] = display or item["name"]
    item["slug"] = slug
    if desc:
        item["description"] = desc
    item["vetting_status"] = report["status"]
    item["vetting_findings"] = [f["rule"] for f in report["findings"]]
    return item


async def _scan(q: str, sort: str) -> dict:
    async with _client() as client:
        merged: dict[str, dict] = {}
        total_repositories = 0
        rate = {"remaining": None, "reset_at": None}
        for query in _search_queries(q):
            data, response = await _get_json(
                client,
                f"{GITHUB_API}/search/repositories",
                params={"q": query, "sort": sort, "order": "desc", "per_page": 30},
            )
            total_repositories += int(data.get("total_count") or 0)
            info = _rate_info(response)
            if info["remaining"] is not None and (
                rate["remaining"] is None or info["remaining"] < rate["remaining"]
            ):
                rate = info
            for repo in data.get("items", []):
                if repo.get("private") or repo.get("archived") or repo.get("disabled"):
                    continue
                merged.setdefault(repo.get("full_name") or str(repo.get("id")), repo)
        repos = sorted(
            merged.values(),
            key=lambda r: (
                int(r.get("stargazers_count") or 0)
                if sort == "stars"
                else int(r.get("forks_count") or 0)
                if sort == "forks"
                else 0
            ),
            reverse=True,
        )[:MAX_REPOS_SCANNED]
        path_lists = await asyncio.gather(*[_skill_paths(client, r) for r in repos])
        items: list[dict] = []
        for repo, paths in zip(repos, path_lists, strict=False):
            owner = (repo.get("owner") or {}).get("login") or ""
            name = repo.get("name") or ""
            branch = repo.get("default_branch") or "main"
            license_info = repo.get("license") or {}
            for path in paths:
                folder = path.rsplit("/", 2)[-2] if "/" in path else name
                items.append(
                    {
                        "id": f"{owner}/{name}:{path}",
                        "name": folder,
                        "slug": folder.lower(),
                        "description": repo.get("description") or "",
                        "repo": f"{owner}/{name}",
                        "repo_url": repo.get("html_url") or f"https://github.com/{owner}/{name}",
                        "skill_path": path,
                        "skill_url": f"https://github.com/{owner}/{name}/blob/{branch}/{path}",
                        "raw_url": f"{RAW_BASE}/{owner}/{name}/{branch}/{path}",
                        "stars": int(repo.get("stargazers_count") or 0),
                        "forks": int(repo.get("forks_count") or 0),
                        "license": license_info.get("spdx_id") or license_info.get("name"),
                        "updated_at": repo.get("pushed_at") or repo.get("updated_at"),
                        "topics": repo.get("topics") or [],
                        "vetting_status": "unknown",
                        "vetting_findings": [],
                        "installed": False,
                    }
                )
        items = items[:MAX_SKILLS]
        semaphore = asyncio.Semaphore(8)
        items = list(await asyncio.gather(*[_preview(client, semaphore, i) for i in items]))
    if sort == "stars":
        items.sort(key=lambda i: (-i["stars"], i["name"].lower()))
    elif sort == "forks":
        items.sort(key=lambda i: (-i["forks"], -i["stars"], i["name"].lower()))
    else:
        items.sort(key=lambda i: (i["updated_at"] or "", i["stars"]), reverse=True)
    return {
        "query": _clean_query(q),
        "sort": sort,
        "items": items,
        "total_repositories": total_repositories,
        "repositories_scanned": len(repos),
        "cached": False,
        "stale": False,
        "fetched_at": datetime.now(UTC).isoformat(),
        "rate_limit": rate,
        "token_required": False,
    }


async def search_skills_store(
    q: str = "", sort: str = "stars", refresh: bool = False
) -> dict:
    """Cached GitHub skills scan; stale copy wins over a rate-limit error."""
    sort = sort if sort in SORTS else "stars"
    key = (_clean_query(q).lower(), sort)
    now = time.monotonic()
    cached = _cache.get(key)
    if cached and not refresh and now - cached[0] < CACHE_TTL_SECONDS:
        return {**cached[1], "cached": True, "stale": False}
    # Bound locks too: failed/rate-limited distinct queries never reach
    # the cache eviction below, so prune idle uncached locks here.
    if len(_locks) > 64:
        for stale in [k for k, lk in _locks.items() if k not in _cache and not lk.locked()]:
            del _locks[stale]
    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock:
        now = time.monotonic()
        cached = _cache.get(key)
        if cached and not refresh and now - cached[0] < CACHE_TTL_SECONDS:
            return {**cached[1], "cached": True, "stale": False}
        try:
            payload = await _scan(q, sort)
        except _GitHubRateLimited as exc:
            if cached and now - cached[0] < STALE_TTL_SECONDS:
                return {
                    **cached[1],
                    "cached": True,
                    "stale": True,
                    "rate_limit": _rate_info(exc.response),
                }
            reset = _rate_info(exc.response)["reset_at"]
            raise RateLimitedError(
                "GitHub rate limit reached (no token is used). "
                + (f"Try again after {reset}." if reset else "Try again shortly.")
            ) from None
        except httpx.HTTPError:
            if cached and now - cached[0] < STALE_TTL_SECONDS:
                return {**cached[1], "cached": True, "stale": True}
            raise ProviderUnavailableError(
                "Could not reach GitHub. Check the internet connection and try again."
            ) from None
        _cache[key] = (time.monotonic(), payload)
        # Bound cache/locks: distinct search queries must not grow
        # memory unbounded over a long-running desktop session.
        while len(_cache) > 32:
            oldest = min(_cache, key=lambda k: _cache[k][0])
            del _cache[oldest]
            _locks.pop(oldest, None)
        return payload
