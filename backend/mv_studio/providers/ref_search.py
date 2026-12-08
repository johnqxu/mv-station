"""Multi-source web reference image search (Bing Images + Wikimedia Commons) and safe download."""

import asyncio
import html
import ipaddress
import json
import os
import re
import socket
import tempfile
from pathlib import Path
from urllib.parse import urlparse
import httpx

from mv_studio.providers.base import RefCandidate

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}
_WIKI_HEADERS = {
    "User-Agent": "MVDirectorStudio/0.1 (local workbench)",
}
_IMAGE_ACCEPT = "image/jpeg,image/png,image/webp,image/*,*/*;q=0.8"
_HOTLINK_WAF_STATUSES = {401, 403, 406, 412, 429}
_BING_TS_RE = re.compile(r"^https?://ts(\d+)\.mm\.bing\.net(/.*)$", re.IGNORECASE)
_BING_TSE_CN_RE = re.compile(r"^https?://tse(\d+)-mm\.cn\.bing\.net(/.*)$", re.IGNORECASE)


def _format_exc(exc: Exception) -> str:
    msg = str(exc).strip()
    return f"{type(exc).__name__}: {msg}" if msg else type(exc).__name__


def normalize_bing_thumb_url(url: str) -> str:
    """Rewrite dead ts{N}.mm.bing.net thumbnail URLs to working tse{N}-mm.cn.bing.net endpoints."""
    cleaned = (url or "").strip()
    if not cleaned:
        return ""
    match = _BING_TS_RE.match(cleaned)
    if match:
        return f"https://tse{match.group(1)}-mm.cn.bing.net{match.group(2)}"
    return cleaned


def expand_fallback_urls(fallback_url: str | None) -> list[str]:
    """Expand a thumbnail fallback URL into resilient mirror endpoints (avoiding dead ts* hosts)."""
    cleaned = (fallback_url or "").strip()
    if not cleaned:
        return []
    match_ts = _BING_TS_RE.match(cleaned)
    if match_ts:
        idx, path = match_ts.group(1), match_ts.group(2)
        return [
            f"https://tse{idx}-mm.cn.bing.net{path}",
            f"https://tse{idx}.mm.bing.net{path}",
        ]
    match_cn = _BING_TSE_CN_RE.match(cleaned)
    if match_cn:
        idx, path = match_cn.group(1), match_cn.group(2)
        return [
            cleaned,
            f"https://tse{idx}.mm.bing.net{path}",
        ]
    return [cleaned]


def _looks_like_image_bytes(data: bytes) -> bool:
    if len(data) < 64:
        return False
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if data.startswith(b"\xff\xd8\xff"):
        return True
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return True
    if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
        return True
    if data.startswith(b"BM"):
        return True
    if len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] in (
        b"avif",
        b"avis",
        b"mif1",
        b"heic",
        b"heix",
    ):
        return True
    return False


_BLOCKED_NETWORKS = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("::/128"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("ff00::/8"),
)


def _is_blocked_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        return _is_blocked_ip(ip_obj.ipv4_mapped)
    return any(ip_obj in net for net in _BLOCKED_NETWORKS)


def _validate_public_http_url(url: str) -> str:
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"不支持的参考图链接：{url}")
    host = parsed.hostname.strip().lower()
    if host in ("localhost", "127.0.0.1", "::1"):
        raise PermissionError("禁止访问本地回环地址下载参考图。")

    try:
        ip_literal = ipaddress.ip_address(host)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        if _is_blocked_ip(ip_literal):
            raise PermissionError("禁止访问内网或保留 IP 下载参考图。")
    else:
        try:
            infos = socket.getaddrinfo(host, None)
        except socket.gaierror as exc:
            raise RuntimeError(f"无法解析参考图域名：{host}") from exc
        for info in infos:
            ip_obj = ipaddress.ip_address(info[4][0])
            if _is_blocked_ip(ip_obj):
                raise PermissionError("禁止访问解析到内网的域名下载参考图。")

    return parsed.geturl()


class WebRefSearchProvider:
    """Searches public web image repositories without external paid API keys."""

    def __init__(self, timeout_s: float = 12.0) -> None:
        self.timeout_s = timeout_s

    async def _search_bing(self, client: httpx.AsyncClient, query: str, limit: int) -> list[RefCandidate]:
        resp = await client.get(
            "https://www.bing.com/images/async",
            params={"q": query, "first": 1, "count": max(12, limit * 2), "mmasync": 1},
            headers=_BROWSER_HEADERS,
            follow_redirects=True,
        )
        if resp.status_code >= 400:
            return []
        matches = re.findall(r'm="(\{[^"]*?murl[^"]*?\})"', resp.text)
        out: list[RefCandidate] = []
        for raw in matches:
            try:
                obj = json.loads(html.unescape(raw))
            except Exception:
                continue
            murl = str(obj.get("murl") or "").strip()
            turl = normalize_bing_thumb_url(str(obj.get("turl") or ""))
            if not murl.startswith(("http://", "https://")):
                continue
            w = int(obj.get("w") or obj.get("mw") or 0)
            h = int(obj.get("h") or obj.get("mh") or 0)
            if (w and w < 180) or (h and h < 180):
                continue
            title = str(obj.get("t") or "").strip()
            out.append(
                RefCandidate(
                    source="bing_images",
                    url_or_path=murl,
                    thumb_url=turl or murl,
                    width=w,
                    height=h,
                    title=title,
                    tags=[query],
                )
            )
            if len(out) >= limit:
                break
        return out

    async def _search_wikimedia(self, client: httpx.AsyncClient, query: str, limit: int) -> list[RefCandidate]:
        resp = await client.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                "generator": "search",
                "gsrsearch": f"{query} filetype:bitmap",
                "gsrnamespace": 6,
                "gsrlimit": max(8, limit),
                "prop": "imageinfo",
                "iiprop": "url|size|mime",
                "iiurlwidth": 640,
                "format": "json",
            },
            headers=_WIKI_HEADERS,
            follow_redirects=True,
        )
        if resp.status_code >= 400:
            return []
        pages = (resp.json().get("query") or {}).get("pages") or {}
        out: list[RefCandidate] = []
        for page in pages.values():
            ii_list = page.get("imageinfo") or []
            if not ii_list:
                continue
            ii = ii_list[0]
            mime = str(ii.get("mime") or "").lower()
            if mime not in ("image/jpeg", "image/png", "image/webp"):
                continue
            url = str(ii.get("url") or "").strip()
            thumb = str(ii.get("thumburl") or url).strip()
            w = int(ii.get("width") or 0)
            h = int(ii.get("height") or 0)
            if not url or (w and w < 200) or (h and h < 200):
                continue
            title = str(page.get("title") or "").replace("File:", "").strip()
            out.append(
                RefCandidate(
                    source="wikimedia",
                    url_or_path=url,
                    thumb_url=thumb,
                    width=w,
                    height=h,
                    title=title,
                    tags=[query],
                )
            )
            if len(out) >= limit:
                break
        return out

    async def search(self, query: str, limit: int = 12) -> list[RefCandidate]:
        cleaned = (query or "").strip()
        if not cleaned:
            raise ValueError("请输入要搜索的参考图关键词。")
        cap = max(1, min(24, limit))

        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            bing_task = self._search_bing(client, cleaned, cap)
            wiki_task = self._search_wikimedia(client, cleaned, max(4, cap // 2))
            results = await asyncio.gather(bing_task, wiki_task, return_exceptions=True)

        bing_items = results[0] if isinstance(results[0], list) else []
        wiki_items = results[1] if isinstance(results[1], list) else []

        seen: set[str] = set()
        merged: list[RefCandidate] = []
        for item in [*bing_items, *wiki_items]:
            if item.url_or_path in seen:
                continue
            seen.add(item.url_or_path)
            merged.append(item)
            if len(merged) >= cap:
                break
        return merged

    def candidate_download_urls(self, url: str, fallback_url: str | None = None) -> list[str]:
        """Build deduplicated download URL order: primary (normalized if Bing ts*) then fallback mirrors."""
        raw_candidates: list[str] = []
        primary = (url or "").strip()
        if primary:
            if _BING_TS_RE.match(primary):
                raw_candidates.extend(expand_fallback_urls(primary))
            else:
                raw_candidates.append(primary)
        raw_candidates.extend(expand_fallback_urls(fallback_url))
        deduped: list[str] = []
        seen: set[str] = set()
        for item in raw_candidates:
            if item and item not in seen:
                seen.add(item)
                deduped.append(item)
        return deduped

    async def _fetch_bytes(self, client: httpx.AsyncClient, url: str, max_bytes: int) -> bytes:
        safe_url = await asyncio.to_thread(_validate_public_http_url, url)
        parsed = urlparse(safe_url)
        header_profiles = [
            {
                **_BROWSER_HEADERS,
                "Accept": _IMAGE_ACCEPT,
            },
            {
                "User-Agent": "MVDirectorStudio/0.1",
                "Accept": "image/jpeg,image/png,image/webp,*/*;q=0.8",
            },
            {
                **_BROWSER_HEADERS,
                "Accept": _IMAGE_ACCEPT,
                "Referer": f"{parsed.scheme}://{parsed.netloc}/",
            },
        ]

        last_err: Exception | None = None
        for headers in header_profiles:
            try:
                resp = await client.get(safe_url, headers=headers, follow_redirects=True)
            except Exception as exc:
                last_err = exc
                break

            if resp.status_code in _HOTLINK_WAF_STATUSES:
                last_err = RuntimeError(f"HTTP {resp.status_code}")
                continue
            if resp.status_code >= 400:
                last_err = RuntimeError(f"HTTP {resp.status_code}")
                break

            raw = resp.content
            if len(raw) > max_bytes:
                raise ValueError("下载的参考图体积超过 25MB 上限。")
            content_type = (resp.headers.get("content-type") or "").lower()
            if _looks_like_image_bytes(raw) or (content_type.startswith("image/") and len(raw) >= 512):
                return raw

            last_err = ValueError("目标链接返回的不是有效图片数据。")
            continue

        assert last_err is not None
        raise last_err

    async def download_image(
        self,
        url: str,
        dest_path: Path,
        fallback_url: str | None = None,
        max_bytes: int = 25 * 1024 * 1024,
    ) -> Path:
        """Download primary image URL, falling back across normalized CDN/thumbnail URLs."""
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)

        candidates = self.candidate_download_urls(url, fallback_url)
        if not candidates:
            raise ValueError("缺少可下载的参考图链接。")

        async with httpx.AsyncClient(timeout=18.0) as client:
            raw: bytes | None = None
            errors: list[str] = []
            for cand_url in candidates:
                try:
                    raw = await self._fetch_bytes(client, cand_url, max_bytes=max_bytes)
                    break
                except PermissionError:
                    raise
                except Exception as exc:
                    errors.append(_format_exc(exc))
                    continue

        if raw is None:
            detail = "; ".join(errors[-2:]) if errors else "未知错误"
            raise RuntimeError(f"参考图下载失败：{detail}")

        fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", dir=str(dest.parent))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(raw)
            os.replace(tmp_name, dest)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
        return dest
