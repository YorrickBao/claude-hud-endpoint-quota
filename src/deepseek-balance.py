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

DEEPSEEK_BALANCE_CACHE_TTL_SECONDS = 300
DEEPSEEK_BALANCE_REQUEST_TIMEOUT_SECONDS = 2
DEEPSEEK_BALANCE_CACHE_DIRECTORY = (
    Path.home() / ".cache" / "claude-code" / "deepseek-balance"
)
DEEPSEEK_BALANCE_API_PATH = "/user/balance"


def deepseek_api_origin(base_url):
    try:
        parsed = urlparse(base_url)
        host = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError:
        return None

    if parsed.scheme != "https" or parsed.username or parsed.password:
        return None
    if host != "api.deepseek.com":
        return None

    port_suffix = f":{port}" if port else ""
    return f"https://{host}{port_suffix}"


def cache_paths(origin, token):
    identity = hashlib.sha256(f"{origin}\0{token}".encode()).hexdigest()[:24]
    return (
        DEEPSEEK_BALANCE_CACHE_DIRECTORY / f"{identity}.json",
        DEEPSEEK_BALANCE_CACHE_DIRECTORY / f"{identity}.lock",
    )


def read_cache(cache_file, allow_stale=False):
    try:
        if not allow_stale:
            age = time.time() - cache_file.stat().st_mtime
            if age >= DEEPSEEK_BALANCE_CACHE_TTL_SECONDS:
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


def request_balance(api_origin, token):
    # Normalise the token: DeepSeek requires "Bearer <key>".
    auth = token if token.startswith("Bearer ") else f"Bearer {token}"
    request = urllib.request.Request(
        f"{api_origin}{DEEPSEEK_BALANCE_API_PATH}",
        method="GET",
        headers={
            "Authorization": auth,
            "Accept": "application/json",
            "Accept-Language": "zh-CN,zh",
        },
    )
    with urllib.request.urlopen(
        request,
        timeout=DEEPSEEK_BALANCE_REQUEST_TIMEOUT_SECONDS,
    ) as response:
        payload = json.load(response)

    if not isinstance(payload, dict):
        raise ValueError("DeepSeek balance response is not an object")
    return payload


def get_balance(api_origin, token):
    try:
        DEEPSEEK_BALANCE_CACHE_DIRECTORY.mkdir(
            parents=True,
            exist_ok=True,
            mode=0o700,
        )
        DEEPSEEK_BALANCE_CACHE_DIRECTORY.chmod(0o700)
    except OSError:
        return None

    cache_file, lock_file = cache_paths(api_origin, token)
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
                data = request_balance(api_origin, token)
                write_cache(cache_file, data)
                return data
            except (OSError, ValueError):
                return read_cache(cache_file, allow_stale=True)
    except OSError:
        return read_cache(cache_file, allow_stale=True)


CURRENCY_MAP = {"CNY": "¥", "USD": "$"}


def format_balance(data):
    if not isinstance(data, dict):
        return ""

    is_available = data.get("is_available")
    if is_available is False:
        return "欠费"  # 欠费

    balance_infos = data.get("balance_infos")
    if not isinstance(balance_infos, list) or not balance_infos:
        return ""

    parts = []
    for info in balance_infos:
        if not isinstance(info, dict):
            continue
        currency = info.get("currency", "").upper()
        symbol = CURRENCY_MAP.get(currency, currency)
        total = info.get("total_balance", "")
        if total:
            # Strip trailing .00 for readability; keep non-integer decimals.
            try:
                num = float(total)
                if num == int(num):
                    total = str(int(num))
            except ValueError:
                pass
            parts.append(f"{symbol}{total}")

    return " ".join(parts)


def main():
    base_url = os.environ.get("ANTHROPIC_BASE_URL", "")
    token = os.environ.get("ANTHROPIC_AUTH_TOKEN", "")
    api_origin = deepseek_api_origin(base_url)

    if not api_origin or not token:
        return

    output = format_balance(get_balance(api_origin, token))
    if output:
        print(output)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # A balance lookup must never hide or delay the main status line.
        sys.exit(0)
