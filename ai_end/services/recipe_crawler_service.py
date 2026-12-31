"""仅从获准的 Cook1Cook 公开站点地图与食谱详情采集，保留原始字段。"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from xml.etree import ElementTree

import requests
from bs4 import BeautifulSoup

SITE = "https://cook1cook.com"
HONG_KONG = timezone(timedelta(hours=8))
RECIPE_URL = re.compile(r"https://cook1cook\.com/(?:[a-z]{2,3}(?:-[a-z]{2})?/)?recipe/([0-9]+)/?", re.I)
MAP_URL = re.compile(r"https://cook1cook\.com/sitemaps/recipes-[0-9]+\.xml")


def published_at(item: dict) -> datetime:
    value = datetime.fromisoformat(str(item.get("datePublished") or ""))
    if value.tzinfo is None:
        value = value.replace(tzinfo=HONG_KONG)
    return value.astimezone(HONG_KONG)


class RecipeCrawlerService:
    def __init__(self, progress=None):
        self.progress = progress
        self.last_request = 0.0

    def _read(self, url: str, *, cover=False) -> bytes:
        # 站点地图属于外部输入。仅请求白名单地址，不跟随登录或验证码重定向。
        if cover:
            parsed = urlsplit(url)
            if parsed.scheme != "https" or parsed.netloc not in {"img.cook1cook.com", "cook1cook.com"}:
                raise ValueError("封面地址不属于 Cook1Cook")
        elif url != SITE + "/sitemap.xml" and not (MAP_URL.fullmatch(url) or RECIPE_URL.fullmatch(url)):
            raise ValueError("非 Cook1Cook 食谱地址")
        time.sleep(max(0.0, self.last_request + 1 - time.monotonic()))
        self.last_request = time.monotonic()
        with requests.get(url, headers={"User-Agent": "SNCP-RecipeCrawler/1.0"},
                          allow_redirects=False, stream=True, timeout=(5, 15)) as response:
            if response.status_code != 200:
                raise ValueError(f"来源请求失败 HTTP {response.status_code}")
            # 限制解压后大小，避免失效页面耗尽工作进程内存。
            limit = (8 if cover else 50 if url.endswith(".xml") else 4) * 1024 * 1024
            body = bytearray()
            for chunk in response.iter_content(65536):
                body.extend(chunk)
                if len(body) > limit:
                    raise ValueError("来源响应超过大小限制")
            return bytes(body)

    def cover(self, url: str) -> bytes:
        return self._read(url, cover=True)

    def _entries(self, url: str, tag: str):
        raw = self._read(url)
        if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
            raise ValueError("不支持的站点地图格式")
        entries = ElementTree.fromstring(raw).findall("{*}" + tag)
        if not entries:
            raise ValueError("站点地图缺少条目")
        for entry in entries:
            yield (entry.findtext("{*}loc") or "").strip(), (entry.findtext("{*}lastmod") or "").strip()

    def discover(self) -> tuple[dict[str, tuple[str, str]], list[str]]:
        maps = {url for url, _ in self._entries(SITE + "/sitemap.xml", "sitemap") if MAP_URL.fullmatch(url)}
        if not maps:
            raise ValueError("站点地图未提供可识别的食谱目录")
        links = {}
        errors = []
        for index, url in enumerate(sorted(maps), 1):
            if self.progress:
                self.progress(f"正在读取食谱目录 {index}/{len(maps)}")
            try:
                invalid = 0
                for link, stamp in self._entries(url, "url"):
                    match = RECIPE_URL.fullmatch(link)
                    if not match:
                        invalid += 1
                        continue
                    key = match[1]
                    if key not in links or "/zh-hk/" in link:
                        links[key] = (link, stamp)
                if invalid:
                    errors.append(f"{url} 有 {invalid} 个无法识别的地址")
            except (ElementTree.ParseError, requests.RequestException, ValueError) as exc:
                errors.append(f"{url} 目录读取失败 {type(exc).__name__}")
        return links, errors

    @staticmethod
    def _extract_jsonld_recipes(html: str) -> list[dict]:
        def walk(node):
            if isinstance(node, list):
                for child in node:
                    yield from walk(child)
            elif isinstance(node, dict):
                types = node.get("@type", [])
                if "Recipe" in (types if isinstance(types, list) else [types]):
                    yield node
                if "@graph" in node:
                    yield from walk(node["@graph"])

        results = []
        for block in BeautifulSoup(html, "html.parser").select('script[type="application/ld+json"]'):
            try:
                results.extend(walk(json.loads(block.string or "")))
            except ValueError:
                continue
        return results

    def detail(self, url: str) -> dict:
        entries = self._extract_jsonld_recipes(self._read(url).decode("utf-8"))
        if len(entries) != 1:
            raise ValueError("详情缺少唯一的 Recipe 结构")
        return entries[0]
