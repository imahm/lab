import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent.parent / "data.json"
MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
API_URL = (
    f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
)

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "title": {"type": "STRING"},
        "items": {
            "type": "ARRAY",
            "minItems": 1,
            "maxItems": 6,
            "items": {
                "type": "OBJECT",
                "properties": {
                    "label": {"type": "STRING"},
                    "summary": {"type": "STRING"},
                    "tag": {"type": "STRING"},
                    "url": {"type": "STRING"},
                },
                "required": ["label", "summary", "tag"],
            },
        },
    },
    "required": ["title", "items"],
}


def call_gemini(api_key: str, prompt: str) -> dict:
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.4,
            "responseMimeType": "application/json",
            "responseSchema": RESPONSE_SCHEMA,
        },
    }
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Gemini API HTTP {exc.code}: {detail}") from exc

    candidates = body.get("candidates") or []
    parts = (candidates[0].get("content") or {}).get("parts") if candidates else []
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
    if not text:
        raise RuntimeError("Gemini returned an empty response.")
    return json.loads(text)


def validate_and_normalize(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("Top-level payload must be a JSON object.")

    title = raw.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Missing or invalid 'title'.")

    items = raw.get("items")
    if not isinstance(items, list) or not (1 <= len(items) <= 6):
        raise ValueError("'items' must be a non-empty list of up to 6 entries.")

    clean_items = []
    for entry in items:
        if not isinstance(entry, dict):
            raise ValueError("Each item must be an object.")
        label = str(entry.get("label", "")).strip()
        summary = str(entry.get("summary", "")).strip()
        tag = str(entry.get("tag", "")).strip()
        if not label or not summary or not tag:
            raise ValueError("Each item requires non-empty label, summary, and tag.")

        clean_entry = {"label": label, "summary": summary, "tag": tag}
        url = entry.get("url")
        if isinstance(url, str) and url.strip():
            trimmed = url.strip()
            if trimmed.startswith(("https://", "http://")):
                clean_entry["url"] = trimmed
        clean_items.append(clean_entry)

    return {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "title": title.strip()[:120],
        "items": clean_items,
    }


def main() -> int:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("Error: GEMINI_API_KEY is not set.", file=sys.stderr)
        return 1

    prompt = (
        "Generate a concise daily sandbox brief with 3 to 5 items for a personal "
        "watchlist/notes page. Keep summaries under 25 words each, avoid HTML, "
        "and only include a 'url' if it is a real https:// link; otherwise omit 'url'."
    )

    data = call_gemini(api_key, prompt)
    normalized = validate_and_normalize(data)

    serialized = json.dumps(normalized, indent=2) + "\n"
    if len(serialized.encode("utf-8")) > 200_000:
        raise ValueError("Serialized data.json exceeded size guard.")

    # Atomic write so a partial write never leaves a truncated file
    tmp_path = DATA_PATH.with_suffix(".json.tmp")
    tmp_path.write_text(serialized, encoding="utf-8")
    tmp_path.replace(DATA_PATH)
    print(f"Updated {DATA_PATH.name} with {len(normalized['items'])} items.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
