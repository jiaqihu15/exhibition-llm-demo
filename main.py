"""Read CSV inquiry, analyse each exhibition inquiry using DeepSeek, and write JSON."""
import argparse
import csv
import json
import math
import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CATEGORIES = {"参展咨询", "参观咨询", "服务咨询", "其他"}
FIELDS = {"company_name", "event_name", "location", "booth_size_sqm", "budget_cny", "requirements", "category", "summary", "requires_follow_up"}


def read_inquiry(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not {"id", "inquiry"}.issubset(reader.fieldnames or []):
            raise ValueError("CSV must contain id and inquiry columns")
        rows = []
        seen = set()
        for line, row in enumerate(reader, 2):
            identifier = (row.get("id") or "").strip()
            if not identifier or identifier in seen:
                raise ValueError(f"Missing or duplicate ID at CSV line {line}")
            seen.add(identifier)
            rows.append((identifier, (row.get("inquiry") or "").strip()))
        return rows


def validate(raw):
    result = json.loads(raw)
    if not isinstance(result, dict) or set(result) != FIELDS:
        raise ValueError("Unexpected JSON fields")
    if not isinstance(result["category"], str) or result["category"] not in CATEGORIES:
        raise ValueError("Invalid category")
    for field in ("company_name", "event_name", "location"):
        value = result[field]
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError(f"Invalid {field}")
    for field in ("booth_size_sqm", "budget_cny"):
        value = result[field]
        if value is not None and (type(value) not in (int, float) or (type(value) is float and not math.isfinite(value)) or value <= 0):
            raise ValueError(f"Invalid {field}")
    if not isinstance(result["requirements"], list) or any(not isinstance(v, str) or not v.strip() for v in result["requirements"]):
        raise ValueError("Invalid requirements")
    if not isinstance(result["summary"], str) or not result["summary"].strip():
        raise ValueError("Missing summary")
    if type(result["requires_follow_up"]) is not bool:
        raise ValueError("requires_follow_up must be boolean")
    return result


def analyse(client, model, prompt, inquiry):
    # SDK retries transient HTTP/network errors (max_retries=2).
    # This loop retries invalid model output only, not permanent API failures.
    # Each row is independent; no previous conversation is sent.
    for attempt in range(2):
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": prompt},
                      {"role": "user", "content": json.dumps({"inquiry": inquiry}, ensure_ascii=False)}],
            response_format={"type": "json_object"},
            # Official Flash API defaults to thinking mode; explicitly disable it.
            extra_body={"thinking": {"type": "disabled"}},
            temperature=0.1,
            max_tokens=800,
        )
        try:
            choice = response.choices[0]
            if choice.finish_reason != "stop" or not isinstance(choice.message.content, str) or not choice.message.content.strip():
                raise ValueError("Empty or incomplete response")
            return validate(choice.message.content)
        except (ValueError, TypeError, IndexError):
            if attempt == 1:
                raise ValueError("Invalid model output after two attempts") from None


def process_batch(rows, analyzer, debug=False):
    results = []
    for identifier, inquiry in rows:
        entry = {"id": identifier, "inquiry": inquiry}
        try:
            if not inquiry:
                raise ValueError("Empty inquiry")
            entry.update(analyzer(inquiry))
            entry["status"] = "ok"
        except Exception as exc:
            # Avoid storing raw API exceptions that may contain sensitive data.
            entry.update(status="error", error=type(exc).__name__)
            if debug:
                # Stack frames only: raw exception messages can contain customer data.
                print(f"{identifier}: {type(exc).__name__}", file=sys.stderr)
                for frame in traceback.extract_tb(exc.__traceback__):
                    print(f"  {frame.filename}:{frame.lineno} in {frame.name}", file=sys.stderr)
        results.append(entry)
        print(f"{identifier}: {entry['status']}")
    return results


def write_output(path, results, mode, model):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"mode": mode, "model": model, "total": len(results),
               "successful": sum(r["status"] == "ok" for r in results),
               "failed": sum(r["status"] == "error" for r in results), "results": results}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def mock_analyze(inquiry):
    # Offline fixture, NOT an LLM. Supports the provided demo dataset only.
    fixtures = json.loads((ROOT / "data/mock_responses.json").read_text(encoding="utf-8"))
    if inquiry not in fixtures:
        raise ValueError("No offline fixture for this inquiry")
    return validate(json.dumps(fixtures[inquiry], ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "data/inquiries.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "output/results.json")
    parser.add_argument("--mock", action="store_true", help="Offline sample fixtures; no API call")
    parser.add_argument("--debug", action="store_true", help="Print exception types and stack frames locally (no raw API messages)")
    args = parser.parse_args()
    if args.input.resolve() == args.output.resolve():
        parser.error("Input and output must be different files")
    try:
        rows = read_inquiry(args.input)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.mock:
        analyzer = mock_analyze
        model = None
    else:
        from dotenv import load_dotenv
        from openai import OpenAI
        load_dotenv(ROOT / ".env")
        key = os.getenv("DEEPSEEK_API_KEY", "").strip()
        if not key or key == "your_api_key_here":
            parser.error("Set DEEPSEEK_API_KEY in .env first")
        model = os.getenv("DEEPSEEK_MODEL", "deepseek-flash").strip() or "deepseek-flash"
        client = OpenAI(api_key=key, base_url="https://api.deepseek.com", timeout=30, max_retries=2)
        prompt = (ROOT / "prompt.txt").read_text(encoding="utf-8")
        analyzer = lambda inquiry: analyse(client, model, prompt, inquiry)
    results = process_batch(rows, analyzer, debug=args.debug)
    payload = write_output(args.output, results, "mock" if args.mock else "live", model)
    print(f"Saved {args.output} | {payload['successful']}/{payload['total']} successful")
    return 1 if payload["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
