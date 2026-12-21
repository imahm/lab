import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent.parent / "data.json"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_WATCHLIST = [
    "GitHub Actions",
    "Python stdlib",
    "Static site security",
    "VTI",
    "SCHD",
]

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
                    "kind": {"type": "STRING"},
                    "url": {"type": "STRING"},
                },
                "required": ["label", "summary", "tag", "kind"],
            },
        },
    },
    "required": ["title", "items"],
}


def load_watchlist() -> list[str]:
    raw = os.environ.get("WATCHLIST", "").strip()
    if not raw:
        return list(DEFAULT_WATCHLIST)

    entries: list[str]
    if raw.startswith("["):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("WATCHLIST JSON array is malformed.") from exc
        if not isinstance(parsed, list):
            raise ValueError("WATCHLIST JSON must be a list of strings.")
        entries = [str(item).strip() for item in parsed if str(item).strip()]
    else:
        entries = [part.strip() for part in raw.split(",") if part.strip()]

    seen: set[str] = set()
    cleaned: list[str] = []
    for entry in entries:
        key = entry.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(entry[:80])
            if len(cleaned) >= 20:
                break

    return cleaned or list(DEFAULT_WATCHLIST)


def build_prompt(watchlist: list[str]) -> str:
    formatted_watchlist = ", ".join(watchlist)
    return (
        "Generate a concise daily watchlist and notes brief with 3 to 5 cards for a "
        "personal engineering and research sandbox.\n"
        f"Watchlist topics and tickers to cover: {formatted_watchlist}\n"
        "Focus on evergreen reference notes, open questions to investigate, and "
        "watchlist reminders (such as build/release checks, docs to verify, or "
        "filing/expense-ratio reminders). Do NOT fabricate breaking news, live "
        "prices, exact software version numbers, or release dates unless explicitly "
        "provided. Keep each summary under 25 words, avoid HTML, set 'kind' to one "
        "of 'watchlist', 'note', or 'check', and omit 'url' unless you are certain "
        "of a real https:// documentation or reference link."
    )


def call_gemini(api_key: str, prompt: str) -> dict:
    model = os.environ.get("GEMINI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    api_url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.4,
            "responseMimeType": "application/json",
            "responseSchema": RESPONSE_SCHEMA,
        },
    }
    req = urllib.request.Request(
        api_url,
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

        kind = str(entry.get("kind", "note")).strip().lower()
        if kind not in {"watchlist", "note", "check"}:
            kind = "note"

        clean_entry = {
            "label": label,
            "summary": summary,
            "tag": f"{tag} · {kind}",
        }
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

    watchlist = load_watchlist()
    prompt = build_prompt(watchlist)

    data = call_gemini(api_key, prompt)
    normalized = validate_and_normalize(data)

    serialized = json.dumps(normalized, indent=2) + "\n"
    if len(serialized.encode("utf-8")) > 200_000:
        raise ValueError("Serialized data.json exceeded size guard.")

    tmp_path = DATA_PATH.with_suffix(".json.tmp")
    tmp_path.write_text(serialized, encoding="utf-8")
    tmp_path.replace(DATA_PATH)
    print(
        f"Updated {DATA_PATH.name} with {len(normalized['items'])} items "
        f"(watchlist: {', '.join(watchlist)})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
