"""OpenAI musical review of existing analytical evidence."""

from __future__ import annotations

import json
import os
from pathlib import Path

import requests


PACKAGE = Path(__file__).resolve().parents[1]
PROJECT = PACKAGE.parent

MAX_REPORT_BYTES = 512 * 1024


class ReviewError(RuntimeError):
    """Safe, user-facing review failure."""


def read_api_key(name: str, path: Path) -> str:
    """Read a credential without executing or exporting .env."""

    value = os.environ.get(name, "").strip()

    if value:
        return value

    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        raise ReviewError("API credential unavailable.") from None

    for line in lines:
        line = line.strip()

        if line.startswith("export "):
            line = line[7:].lstrip()

        key, sep, raw = line.partition("=")

        if not sep or key.strip() != name:
            continue

        raw = raw.strip()

        if raw.startswith(("'", '"')):
            quote = raw[0]
            end = raw.find(quote, 1)

            if end < 0:
                continue

            value = raw[1:end]
        else:
            value = raw.split(" #", 1)[0].strip()

        if value:
            return value

    raise ReviewError("API credential unavailable.")


def generate_review(
    report: str,
    *,
    config_path: Path = PACKAGE / "models.json",
    env_path: Path = PROJECT / ".env",
    boot_path: Path = PACKAGE / "data" / "review_boot.txt",
    instructions: str | None = None,
) -> str:
    """Send one analytical report and return its musical review."""

    if not isinstance(report, str) or not report.strip():
        raise ReviewError("Analytical report is empty.")

    if len(report.encode("utf-8")) > MAX_REPORT_BYTES:
        raise ReviewError("Analytical report exceeds review limit.")

    try:
        config = json.loads(
            config_path.read_text(encoding="utf-8")
        )["models"]["openai"]

        model = config["model"]
        base_url = config["base_url"].rstrip("/")
        key_name = config["api_key_env"]
        timeout = float(config["timeout"])
        options = config.get("options", {})
        boot = boot_path.read_text(encoding="utf-8") if instructions is None else instructions

        if not all(
            isinstance(v, str) and v.strip()
            for v in (model, base_url, key_name, boot)
        ):
            raise ValueError

        if not base_url.startswith("https://"):
            raise ValueError

        if not 0 < timeout <= 600:
            raise ValueError

        if not isinstance(options, dict):
            raise ValueError

    except (OSError, ValueError, TypeError, KeyError):
        raise ReviewError("Invalid review configuration.") from None

    key = read_api_key(key_name, env_path)

    if base_url.endswith("/chat/completions"):
        endpoint = base_url
    elif base_url.endswith("/v1"):
        endpoint = base_url + "/chat/completions"
    else:
        endpoint = base_url + "/v1/chat/completions"

    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": boot,
            },
            {
                "role": "user",
                "content": report,
            },
        ],
    }

    # Use configured completion budget, without inventing
    # sampling parameters unsupported by the selected model.
    if "max_completion_tokens" in options:
        limit = options["max_completion_tokens"]

        if type(limit) is not int or limit <= 0:
            raise ReviewError("Invalid review completion budget.")

        payload["max_completion_tokens"] = limit

    try:
        response = requests.post(
            endpoint,
            headers={
                "Authorization": "Bearer " + key,
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=(10.0, timeout),
            allow_redirects=False,
        )

    except requests.Timeout:
        raise ReviewError("Review request timed out.") from None

    except requests.RequestException:
        raise ReviewError("Review service unavailable.") from None

    if response.status_code != 200:
        raise ReviewError(
            f"Review service returned HTTP {response.status_code}."
        )

    try:
        choice = response.json()["choices"][0]
        text = choice["message"]["content"]

        if not isinstance(text, str) or not text.strip():
            raise ValueError

    except (ValueError, TypeError, KeyError, IndexError):
        raise ReviewError("Review response was empty or invalid.") from None

    if choice.get("finish_reason") == "length":
        raise ReviewError("Review exceeded its completion budget.")

    return text.strip()
