"""Official GitHub REST API v3 connector (supports github.com & GitHub Enterprise Server).

Discovers architecture docs, READMEs, ADRs, OpenAPI specs, protobufs, Terraform files,
and release notes across 1 to N repositories with smart noise exclusions, rate-limit
backoff, incremental cursor support, and team ACL capture.
"""

from __future__ import annotations

import asyncio
import base64
from datetime import date
import fnmatch
import logging
from typing import Any

import httpx

logger = logging.getLogger("apila.connectors.github")

from app.modules.connectors.adapters.base import (
    AttachmentRef,
    ConnectorError,
    ConnectorPermissionError,
    ConnectorRateLimitError,
    ConnectionTestResult,
    DiscoveryPage,
    RateLimiter,
    SourceItem,
    SourceVersion,
    parse_iso_dt,
)

DEFAULT_INCLUDE_PATTERNS = [
    "README*",
    "readme*",
    "docs/**",
    "doc/**",
    "adr/**",
    "ADRs/**",
    "architecture/**",
    "openapi*.y*ml",
    "openapi*.json",
    "swagger*.y*ml",
    "*.proto",
    "*.tf",
]

DEFAULT_EXCLUDE_PATTERNS = [
    "node_modules/**",
    "vendor/**",
    "dist/**",
    "build/**",
    ".git/**",
    "*.lock",
    "package-lock.json",
    "*.min.js",
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.gif",
    "*.zip",
    "*.jar",
]


def path_matches_filters(
    path: str,
    include_patterns: list[str] | None = None,
    exclude_patterns: list[str] | None = None,
) -> bool:
    """Return True if a repo file path passes include/exclude glob patterns."""
    norm = path.lstrip("/")
    excludes = exclude_patterns if exclude_patterns is not None else DEFAULT_EXCLUDE_PATTERNS
    for pat in excludes:
        if fnmatch.fnmatch(norm, pat) or fnmatch.fnmatch(norm.lower(), pat.lower()):
            return False
    includes = include_patterns if include_patterns else DEFAULT_INCLUDE_PATTERNS
    for pat in includes:
        if fnmatch.fnmatch(norm, pat) or fnmatch.fnmatch(norm.lower(), pat.lower()):
            return True
    return False


class GitHubConnector:
    connector_type = "github"
    is_mock = False

    def __init__(
        self,
        *,
        base_url: str | None = None,
        access_token: str | None = None,
        rate_limit_rpm: int = 120,
        client: httpx.AsyncClient | None = None,
        include_patterns: list[str] | None = None,
        exclude_patterns: list[str] | None = None,
    ) -> None:
        self.base_url = (base_url or "https://api.github.com").rstrip("/")
        self._token = access_token or ""
        self._limiter = RateLimiter(rate_limit_rpm)
        self._client = client
        self._include = include_patterns or list(DEFAULT_INCLUDE_PATTERNS)
        self._exclude = exclude_patterns or list(DEFAULT_EXCLUDE_PATTERNS)

    def _headers(self) -> dict[str, str]:
        h = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self._token:
            h["Authorization"] = f"Bearer {self._token}"
        return h

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self.base_url}/{path.lstrip('/')}"
        for attempt in range(3):
            await self._limiter.acquire()
            if self._client is not None:
                resp = await self._client.get(url, headers=self._headers(), params=params, timeout=30.0)
            else:
                async with httpx.AsyncClient() as ac:
                    resp = await ac.get(url, headers=self._headers(), params=params, timeout=30.0)
            if resp.status_code in (401, 403):
                remaining = resp.headers.get("X-RateLimit-Remaining")
                if resp.status_code == 403 and remaining == "0":
                    wait_s = min(5.0, float(resp.headers.get("Retry-After", "1") or "1"))
                    if attempt < 2:
                        await asyncio.sleep(wait_s)
                        continue
                    raise ConnectorRateLimitError(f"GitHub rate limit exhausted on {path}")
                raise ConnectorPermissionError(f"GitHub {resp.status_code} on {path} (fail closed).")
            if resp.status_code == 429:
                wait_s = min(5.0, float(resp.headers.get("Retry-After", "1") or "1"))
                if attempt < 2:
                    await asyncio.sleep(wait_s)
                    continue
                raise ConnectorRateLimitError(f"GitHub 429 rate limited on {path}")
            if resp.status_code >= 400:
                raise ConnectorError(f"GitHub HTTP {resp.status_code} on {path}: {resp.text[:200]}")
            return resp.json()
        raise ConnectorRateLimitError(f"GitHub request exhausted retries: {path}")

    async def test_connection(self) -> ConnectionTestResult:
        try:
            me = await self._get("/user")
            login = me.get("login", "authenticated") if isinstance(me, dict) else "ok"
            return ConnectionTestResult(
                ok=True,
                status="healthy",
                source_mode="live",
                message=f"Connected to GitHub API ({self.base_url}) as '{login}'.",
            )
        except ConnectorPermissionError as exc:
            return ConnectionTestResult(ok=False, status="error", source_mode="live", message=str(exc))
        except Exception as exc:
            return ConnectionTestResult(ok=False, status="error", source_mode="live", message=str(exc))

    def _parse_scope(self, scope: str) -> tuple[str, str | None]:
        """Parse 'owner/repo', 'owner/repo@branch', or 'org:my-org'."""
        raw = scope.strip()
        if "@" in raw:
            repo_part, branch = raw.split("@", 1)
            return repo_part.strip(), branch.strip() or None
        return raw, None

    async def _repo_acl_principals(self, repo: str, private: bool) -> list[str]:
        if not private:
            return []
        try:
            teams = await self._get(f"/repos/{repo}/teams")
            if isinstance(teams, list) and teams:
                return [f"github-team:{t.get('slug', '')}" for t in teams if t.get("slug")]
        except ConnectorError as exc:
            logger.debug("GitHub teams ACL lookup unavailable for %s: %s", repo, exc)
        return [f"github-repo:{repo}"]

    async def _fetch_file_content(self, repo: str, path: str, ref: str | None) -> str:
        params = {"ref": ref} if ref else None
        data = await self._get(f"/repos/{repo}/contents/{path}", params=params)
        if not isinstance(data, dict):
            return ""
        raw_b64 = str(data.get("content", "") or "")
        enc = str(data.get("encoding", "") or "")
        if enc == "base64" and raw_b64:
            return base64.b64decode(raw_b64).decode("utf-8", errors="replace")
        return raw_b64

    async def discover(
        self,
        scope: str,
        *,
        cursor: str | None = None,
        page_size: int = 50,
        since_date: date | None = None,
        include_patterns: list[str] | None = None,
        exclude_patterns: list[str] | None = None,
    ) -> DiscoveryPage:
        inc = include_patterns or self._include
        exc = exclude_patterns or self._exclude

        # Support org:<org> wildcard discovery across many repositories
        if scope.startswith("org:"):
            org = scope.split(":", 1)[1].strip()
            page_num = int(cursor) if cursor and cursor.isdigit() else 1
            repos = await self._get(f"/orgs/{org}/repos", params={"per_page": min(page_size, 50), "page": page_num})
            items: list[SourceItem] = []
            if isinstance(repos, list):
                for r in repos:
                    full = str(r.get("full_name", ""))
                    if not full:
                        continue
                    sub = await self.discover(
                        full,
                        page_size=min(page_size, 15),
                        since_date=since_date,
                        include_patterns=inc,
                        exclude_patterns=exc,
                    )
                    items.extend(sub.items)
                nxt = str(page_num + 1) if len(repos) >= min(page_size, 50) else None
                return DiscoveryPage(items=items, next_cursor=nxt)
            return DiscoveryPage(items=[], next_cursor=None)

        repo, branch = self._parse_scope(scope)
        repo_meta = await self._get(f"/repos/{repo}")
        default_branch = branch or str(repo_meta.get("default_branch", "main"))
        private = bool(repo_meta.get("private", False))
        acl = await self._repo_acl_principals(repo, private)
        tree_resp = await self._get(f"/repos/{repo}/git/trees/{default_branch}", params={"recursive": "1"})
        tree_entries = tree_resp.get("tree", []) if isinstance(tree_resp, dict) else []

        matched = [
            e for e in tree_entries
            if e.get("type") == "blob" and path_matches_filters(str(e.get("path", "")), inc, exc)
        ]
        offset = int(cursor) if cursor and cursor.isdigit() else 0
        slice_ = matched[offset : offset + page_size]
        next_cursor = str(offset + page_size) if offset + page_size < len(matched) else None

        items: list[SourceItem] = []
        for entry in slice_:
            fpath = str(entry.get("path", ""))
            sha = str(entry.get("sha", ""))[:12]
            ext_id = f"GH:{repo}:{fpath}"
            try:
                content = await self._fetch_file_content(repo, fpath, default_branch)
            except ConnectorPermissionError as perm_err:
                items.append(
                    SourceItem(
                        external_id=ext_id,
                        source_type="github_doc",
                        title=f"{repo}/{fpath}",
                        url=f"https://github.com/{repo}/blob/{default_branch}/{fpath}",
                        content_text="",
                        version_label=f"{default_branch}@{sha}",
                        acl_principals=acl,
                        is_mock=False,
                        access_denied=True,
                        access_error=str(perm_err),
                    )
                )
                continue

            modified = parse_iso_dt(repo_meta.get("pushed_at"))
            if since_date and modified and modified.date() < since_date:
                continue

            stype = "api_spec" if ("openapi" in fpath.lower() or "swagger" in fpath.lower() or fpath.endswith(".proto")) else "github_doc"
            items.append(
                SourceItem(
                    external_id=ext_id,
                    source_type=stype,
                    title=f"{repo} · {fpath}",
                    url=f"https://github.com/{repo}/blob/{default_branch}/{fpath}",
                    content_text=content,
                    version_label=f"{default_branch}@{sha}",
                    owner_name=str(repo_meta.get("owner", {}).get("login") or "") or None,
                    approval_status="approved" if default_branch in ("main", "master") else "draft",
                    modified_at=modified,
                    labels=[f"repo:{repo}", f"branch:{default_branch}"],
                    acl_principals=acl,
                    metadata={"repo": repo, "branch": default_branch, "path": fpath, "sha": sha},
                    is_mock=False,
                )
            )
        return DiscoveryPage(items=items, next_cursor=next_cursor)

    async def fetch_item(self, external_id: str) -> SourceItem:
        # Format: GH:owner/repo:path/to/file
        parts = external_id.split(":", 2)
        if len(parts) != 3 or parts[0] != "GH":
            raise KeyError(f"Invalid GitHub external_id: {external_id}")
        _, repo, fpath = parts
        content = await self._fetch_file_content(repo, fpath, None)
        return SourceItem(
            external_id=external_id,
            source_type="github_doc",
            title=f"{repo} · {fpath}",
            url=f"https://github.com/{repo}/blob/main/{fpath}",
            content_text=content,
            version_label="main",
            approval_status="approved",
            is_mock=False,
        )

    async def list_versions(self, external_id: str) -> list[SourceVersion]:
        parts = external_id.split(":", 2)
        if len(parts) != 3 or parts[0] != "GH":
            return []
        _, repo, fpath = parts
        commits = await self._get(f"/repos/{repo}/commits", params={"path": fpath, "per_page": 10})
        if not isinstance(commits, list):
            return []
        out: list[SourceVersion] = []
        for idx, c in enumerate(commits):
            sha = str(c.get("sha", ""))[:12]
            cm = c.get("commit", {}) or {}
            author = (cm.get("author") or {}).get("name")
            dt = parse_iso_dt((cm.get("author") or {}).get("date"))
            out.append(
                SourceVersion(
                    version_label=f"commit-{sha}",
                    revision_number=len(commits) - idx,
                    content_text=str(cm.get("message", "")),
                    author_name=author,
                    approval_status="approved" if idx == 0 else "historical",
                    modified_at=dt,
                )
            )
        return out

    async def list_attachments(self, external_id: str) -> list[AttachmentRef]:
        return []

    async def sync_incremental(
        self,
        scope: str,
        *,
        cursor: str | None = None,
    ) -> DiscoveryPage:
        return await self.discover(scope, cursor=cursor)
