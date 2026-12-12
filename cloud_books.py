"""Public catalogue metadata; no copyrighted full-text downloads."""
import gzip
import http.client
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

import config

RETRYABLE_HTTP_CODES = {429, 500, 502, 503, 504}
ATTEMPT_TIMEOUTS = (7, 10, 14, 18)


def _decode_body(response):
    raw = response.read(4_000_000)
    encoding = (response.headers.get("Content-Encoding") or "").lower()
    if "gzip" in encoding:
        raw = gzip.decompress(raw)
    return json.loads(raw)


def fetch(url):
    agent = "GranthLok/2.1"
    if os.getenv("GL_API_CONTACT"):
        agent += " (" + os.environ["GL_API_CONTACT"] + ")"
    headers = {
        "User-Agent": agent,
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
        "Connection": "close",
    }
    last_exc = None
    for idx, timeout in enumerate(ATTEMPT_TIMEOUTS):
        try:
            req = Request(url, headers=headers)
            with urlopen(req, timeout=timeout) as response:
                return _decode_body(response)
        except HTTPError as exc:
            last_exc = exc
            if exc.code not in RETRYABLE_HTTP_CODES or idx == len(ATTEMPT_TIMEOUTS) - 1:
                raise
        except (URLError, TimeoutError, http.client.HTTPException, OSError, json.JSONDecodeError) as exc:
            last_exc = exc
            reason = str(getattr(exc, "reason", exc)).lower()
            if "certificate" in reason or idx == len(ATTEMPT_TIMEOUTS) - 1:
                raise
        time.sleep(0.35 * (idx + 1))
    raise last_exc


def error_message(exc):
    if isinstance(exc, HTTPError):
        return {
            400: "HTTP 400: invalid request or API key; verify Google Books configuration",
            401: "HTTP 401: authentication failed",
            403: "HTTP 403: access denied; check API key, restrictions or firewall",
            429: "HTTP 429: rate limit reached; retry later",
            503: "HTTP 503: provider temporarily unavailable",
        }.get(exc.code, f"HTTP {exc.code}: provider request failed")
    if isinstance(exc, (URLError, TimeoutError, http.client.HTTPException, OSError)):
        reason = str(getattr(exc, "reason", exc)).lower()
        if "certificate" in reason:
            return "TLS certificate verification failed; check system clock and trusted certificates"
        if "timed out" in reason or isinstance(exc, TimeoutError):
            return "Request timed out; provider did not respond in time. Please retry."
        if any(tok in reason for tok in ("10054", "reset", "aborted", "eof", "remote")):
            return "Connection was reset by the remote server; please retry in a moment."
        if any(tok in reason for tok in ("getaddrinfo", "name or service", "nodename", "11001", "11002")):
            return "DNS lookup failed; check internet connection, DNS or proxy settings."
        return "Network connection failed; check internet, firewall and proxy."
    return "Unexpected provider response; try a different search or retry later"


def values(x, key):
    value = x.get(key) or []
    return value if isinstance(value, list) else [value]


def open_library(term):
    data = fetch(
        "https://openlibrary.org/search.json?"
        + urlencode(
            {
                "q": term,
                "limit": 20,
                "fields": "key,title,author_name,isbn,first_publish_year,publisher,subject,cover_i",
            }
        )
    )
    return [
        dict(
            title=x.get("title", ""),
            author=", ".join(values(x, "author_name")[:3]),
            isbn=next(iter(values(x, "isbn")), ""),
            year=str(x.get("first_publish_year", "")),
            publisher=next(iter(values(x, "publisher")), ""),
            category=next(iter(values(x, "subject")), ""),
            cover="https://covers.openlibrary.org/b/id/" + str(x["cover_i"]) + "-M.jpg"
            if x.get("cover_i")
            else "",
            link="https://openlibrary.org"
            + ("/works/" + x["key"] if not x["key"].startswith("/") else x["key"])
            if re.fullmatch(r"(?:/works/)?OL\d+W", x.get("key") or "")
            else "",
            source="Open Library",
            description="",
        )
        for x in data.get("docs", [])
    ]


def google_key():
    key = (
        os.getenv("GL_GOOGLE_BOOKS_API_KEY")
        or os.getenv("GL_GOOGLE_BOOKS_KEY")
        or getattr(config, "GOOGLE_BOOKS_API_KEY", "")
        or ""
    ).strip()
    return "" if key.upper() in {"YOUR_API_KEY", "YOUR_ACTUAL_API_KEY", "PASTE_YOUR_REAL_API_KEY_HERE"} else key


def google_books(term):
    params = {"q": term, "maxResults": 20}
    if google_key():
        params["key"] = google_key()
    data = fetch("https://www.googleapis.com/books/v1/volumes?" + urlencode(params))
    results = []
    for item in data.get("items", []):
        x = item.get("volumeInfo", {})
        ids = values(x, "industryIdentifiers")
        ident = next(
            (i["identifier"] for i in ids if i.get("type") == "ISBN_13"),
            next((i.get("identifier", "") for i in ids), ""),
        )
        vid = quote(item.get("id", ""), safe="")
        results.append(
            dict(
                title=x.get("title", ""),
                author=", ".join(values(x, "authors")),
                isbn=ident,
                year=str(x.get("publishedDate") or "")[:4],
                publisher=x.get("publisher", ""),
                category=next(iter(values(x, "categories")), ""),
                cover="https://books.google.com/books/content?id=" + vid + "&printsec=frontcover&img=1&zoom=1",
                link="https://books.google.com/books?id=" + vid,
                source="Google Books",
                description=str(x.get("description") or "")[:450],
            )
        )
    return results


@lru_cache(maxsize=128)
def cached_provider(name, term, bucket):
    return (open_library if name == "Open Library" else google_books)(term)


def search(term):
    results = []
    errors = []
    seen = set()
    with ThreadPoolExecutor(max_workers=2) as pool:
        names = ["Open Library"]
        if google_key():
            names.append("Google Books")
        jobs = [(name, pool.submit(cached_provider, name, term, int(time.time() // 300))) for name in names]
        for name, job in jobs:
            try:
                for b in job.result():
                    key = (b["title"].casefold().strip(), b["author"].casefold().strip())
                    if b["title"] and key not in seen:
                        results.append(b)
                        seen.add(key)
            except Exception as exc:
                errors.append(name + ": " + error_message(exc))
    return results, errors
