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

ZHIPU_QUOTA_CACHE_TTL_SECONDS = 300
ZHIPU_QUOTA_REQUEST_TIMEOUT_SECONDS = 2
ZHIPU_QUOTA_CACHE_DIRECTORY = (
    Path.home() / ".cache" / "claude-code" / "zhipu-quota"
)
ZHIPU_QUOTA_API_PATH = "/api/monitor/usage/quota/limit"


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block redirects so the bearer token is never forwarded to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def zhipu_api_origin(base_url):
    try:
        parsed = urlparse(base_url)
        host = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError:
        return None

    if parsed.scheme != "https" or parsed.username or parsed.password:
        return None

    # Z.ai (api.z.ai) and BigModel (open.bigmodel.cn) are Zhipu AI's
    # international and domestic endpoints; they share the same
    # /api/monitor/usage/quota/limit API and token auth, so both are accepted.
    supported = (
        host == "bigmodel.cn"
        or host.endswith(".bigmodel.cn")
        or host == "z.ai"
        or host.endswith(".z.ai")
    )
    if not supported:
        return None

    port_suffix = f":{port}" if port else ""
    return f"https://{host}{port_suffix}"


def cache_paths(host, token):
    identity = hashlib.sha256(f"{host}\0{token}".encode()).hexdigest()[:24]
    return (
        ZHIPU_QUOTA_CACHE_DIRECTORY / f"{identity}.json",
        ZHIPU_QUOTA_CACHE_DIRECTORY / f"{identity}.lock",
    )


def read_cache(cache_file, allow_stale=False):
    try:
        if not allow_stale:
            age = time.time() - cache_file.stat().st_mtime
            if age >= ZHIPU_QUOTA_CACHE_TTL_SECONDS:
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


def request_quota(api_origin, token):
    request = urllib.request.Request(
        f"{api_origin}{ZHIPU_QUOTA_API_PATH}",
        method="GET",
        headers={
            "Authorization": token,
            "Accept": "application/json",
            "Accept-Language": "zh-CN,zh",
        },
    )
    opener = urllib.request.build_opener(_NoRedirectHandler)
    with opener.open(
        request,
        timeout=ZHIPU_QUOTA_REQUEST_TIMEOUT_SECONDS,
    ) as response:
        payload = json.load(response)

    if not isinstance(payload, dict):
        raise ValueError("Zhipu quota response is not an object")

    data = payload.get("data", payload)
    if not isinstance(data, dict):
        raise ValueError("Zhipu quota data is not an object")
    return data


def get_quota(api_origin, token):
    try:
        ZHIPU_QUOTA_CACHE_DIRECTORY.mkdir(
            parents=True,
            exist_ok=True,
            mode=0o700,
        )
        ZHIPU_QUOTA_CACHE_DIRECTORY.chmod(0o700)
    except OSError:
        return None

    host = urlparse(api_origin).hostname or "zhipu"
    cache_file, lock_file = cache_paths(host, token)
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
                data = request_quota(api_origin, token)
                write_cache(cache_file, data)
                return data
            except (OSError, ValueError):
                return read_cache(cache_file, allow_stale=True)
    except OSError:
        return read_cache(cache_file, allow_stale=True)


def quota_limit_label(limit):
    limit_type = limit.get("type")
    unit = limit.get("unit")
    number = limit.get("number")

    # TIME_LIMIT is the MCP-tool usage quota (cf. z.ai's glm-plan-usage plugin,
    # which labels this entry "MCP usage").
    if limit_type == "TIME_LIMIT":
        return "mcp"
    if limit_type == "TOKENS_LIMIT" and unit == 3 and number:
        return f"{number}h"
    if limit_type == "TOKENS_LIMIT" and unit == 6 and number:
        return f"{number}w"
    return limit_type


def _display_rank(limit):
    """Fixed display order: 5h (0) < 1w (1) < other token limits (2) < mcp (3)."""
    limit_type = limit.get("type")
    if limit_type == "TOKENS_LIMIT":
        unit = limit.get("unit")
        if unit == 3:
            return 0
        if unit == 6:
            return 1
        return 2
    if limit_type == "TIME_LIMIT":
        return 3
    return 4


def format_quota(data):
    if not isinstance(data, dict):
        return ""

    limits = data.get("limits")
    if not isinstance(limits, list):
        return ""

    entries = []
    for limit in limits:
        if not isinstance(limit, dict):
            continue
        label = quota_limit_label(limit)
        percentage = limit.get("percentage")
        if not (label and percentage is not None):
            continue
        entries.append((_display_rank(limit), f"{label}:{percentage}%"))

    entries.sort(key=lambda entry: entry[0])
    return " ".join(piece for _, piece in entries)


def main():
    base_url = os.environ.get("ANTHROPIC_BASE_URL", "")
    token = os.environ.get("ANTHROPIC_AUTH_TOKEN", "")
    api_origin = zhipu_api_origin(base_url)

    if not api_origin or not token:
        return

    output = format_quota(get_quota(api_origin, token))
    if output:
        print(output)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # A quota lookup must never hide or delay the main status line.
        sys.exit(0)
