#!/usr/bin/env python3

import fcntl
import hashlib
import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

KIRO_QUOTA_CACHE_TTL_SECONDS = 60
KIRO_QUOTA_REQUEST_TIMEOUT_SECONDS = 2
KIRO_QUOTA_CACHE_DIRECTORY = (
    Path.home() / ".cache" / "claude-code" / "kiro-quota"
)
KIRO_AGGREGATE_API_PATH = "/api/models/aggregate"


def kiro_api_origin(base_url):
    try:
        parsed = urlparse(base_url)
        host = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError:
        return None

    if host not in ("127.0.0.1", "localhost"):
        return None
    if port != 17890:
        return None

    port_suffix = f":{port}" if port else ""
    scheme = parsed.scheme or "http"
    return f"{scheme}://{host}{port_suffix}"


def cache_key(origin, model, api_key):
    return hashlib.sha256(f"{origin}\0{model}\0{api_key}".encode()).hexdigest()[:24]


def cache_paths(origin, model, api_key):
    ck = cache_key(origin, model, api_key)
    return (
        KIRO_QUOTA_CACHE_DIRECTORY / f"{ck}.json",
        KIRO_QUOTA_CACHE_DIRECTORY / f"{ck}.lock",
    )


def read_cache(cache_file, allow_stale=False):
    try:
        if not allow_stale:
            age = time.time() - cache_file.stat().st_mtime
            if age >= KIRO_QUOTA_CACHE_TTL_SECONDS:
                return None
        return json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_cache(cache_file, data):
    temporary_file = cache_file.with_name(f".{cache_file.name}.{os.getpid()}.tmp")
    try:
        temporary_file.write_text(json.dumps(data), encoding="utf-8")
        temporary_file.chmod(0o600)
        temporary_file.replace(cache_file)
    finally:
        try:
            temporary_file.unlink()
        except FileNotFoundError:
            pass


def request_aggregate(api_origin, model, api_key):
    body = json.dumps({"model": model}).encode("utf-8")
    request = urllib.request.Request(
        f"{api_origin}{KIRO_AGGREGATE_API_PATH}",
        method="POST",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "x-api-key": api_key,
        },
    )
    with urllib.request.urlopen(
        request,
        timeout=KIRO_QUOTA_REQUEST_TIMEOUT_SECONDS,
    ) as response:
        payload = json.load(response)

    if not isinstance(payload, dict):
        raise ValueError("kiro aggregate response is not an object")
    return payload


def get_aggregate(api_origin, model, api_key):
    try:
        KIRO_QUOTA_CACHE_DIRECTORY.mkdir(
            parents=True,
            exist_ok=True,
            mode=0o700,
        )
        KIRO_QUOTA_CACHE_DIRECTORY.chmod(0o700)
    except OSError:
        return None

    cache_file, lock_file = cache_paths(api_origin, model, api_key)
    cached = read_cache(cache_file)
    if cached is not None:
        return cached

    try:
        with lock_file.open("a+") as lock:
            lock_file.chmod(0o600)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return read_cache(cache_file, allow_stale=True)

            cached = read_cache(cache_file)
            if cached is not None:
                return cached

            try:
                data = request_aggregate(api_origin, model, api_key)
                write_cache(cache_file, data)
                return data
            except (OSError, ValueError):
                return read_cache(cache_file, allow_stale=True)
    except OSError:
        return read_cache(cache_file, allow_stale=True)


def format_num(value):
    """Format a float with commas, stripping .00 for integers."""
    if value is None:
        return "—"
    try:
        n = float(value)
    except (ValueError, TypeError):
        return str(value)
    if n == int(n):
        return f"{int(n):,}"
    return f"{n:,.2f}"


def format_quota(data):
    if not isinstance(data, dict):
        return ""
    totals = data.get("totals")
    if not isinstance(totals, dict):
        return ""

    used = totals.get("used")
    limit = totals.get("limit")
    overage_cap = totals.get("overage_cap", 0) or 0

    if used is None and limit is None:
        return ""

    parts = [f"{format_num(used)} / {format_num(limit)}"]
    if overage_cap > 0:
        parts.append(f"(+{format_num(overage_cap)})")

    return " ".join(parts)


def main():
    base_url = os.environ.get("ANTHROPIC_BASE_URL", "")
    model = os.environ.get("ANTHROPIC_MODEL", "")
    api_key = os.environ.get("ANTHROPIC_AUTH_TOKEN", "")
    api_origin = kiro_api_origin(base_url)

    if not api_origin or not model or not api_key:
        return

    output = format_quota(get_aggregate(api_origin, model, api_key))
    if output:
        print(output)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit(0)
