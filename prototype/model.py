import json
import os
import urllib.request
from pathlib import Path

import prompts


def load_env(path=Path(__file__).with_name(".env")):
    # variables already set in the shell win over the file; empty values are skipped
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, _, value = line.strip().partition("=")
        value = value.strip().strip("\"'")
        if value and not name.startswith("#"):
            os.environ.setdefault(name.strip(), value)


load_env()

BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1")
MODEL = os.environ.get("LLM_MODEL", "gpt-6.2-sol")


def build_request(message, today):
    return {
        "model": MODEL,
        "instructions": prompts.SYSTEM_PROMPT,
        "input": [
            {"role": "developer", "content": f"TODAY: {today.isoformat()}"},
            {"role": "user", "content": message},
        ],
        "reasoning": {"effort": "low"},
        "store": False,
        "max_output_tokens": 3000,
        "text": {"format": {"type": "json_schema", "name": "hotel_search", "strict": True, "schema": prompts.SCHEMA}},
    }


def read_answer(response):
    for item in response.get("output", []):
        for part in item.get("content") or []:
            if part.get("type") == "output_text":
                return json.loads(part["text"])
    raise ValueError("no text in the model response")


def ask_model(message, today):
    request = urllib.request.Request(
        f"{BASE_URL}/responses", json.dumps(build_request(message, today)).encode(),
        {"Content-Type": "application/json"})
    # not forwarded if the server redirects to another host
    request.add_unredirected_header("Authorization", f"Bearer {os.environ['LLM_API_KEY']}")
    with urllib.request.urlopen(request, timeout=60) as response:
        return read_answer(json.load(response))
