#!/usr/bin/env python3
"""
smoke_test.py — Quick health + extraction smoke test for Distill 知萃.
Usage: python scripts/smoke_test.py [port] [url]
  port  — API port to test (default: 8768)
  url   — video URL to test extraction with (default: a known-good YouTube video)
"""
import sys
import json
import time
import os
import requests

# Fix Windows console encoding
if sys.platform == "win32":
    sys.stdout = open(sys.stdout.fileno(), mode="w", encoding="utf-8", buffering=1)

API_HOST = "43.129.244.66"
DEFAULT_PORT = 8768
# A short YouTube video known to have auto-generated captions
DEFAULT_URL = "https://youtu.be/dQw4w9WgXcQ"  # Rick Astley (has auto-captions)
POLL_INTERVAL = 3
MAX_POLLS = 30  # generous for DeepSeek API


def check_health(port: int) -> bool:
    r = requests.get(f"http://{API_HOST}:{port}/api/health", timeout=10)
    data = r.json()
    ok = data.get("status") == "ok"
    print(f"  Health: {'OK' if ok else 'FAIL'} {data}")
    return ok


def test_extraction(port: int, url: str) -> bool:
    print(f"  Submitting: {url}")
    r = requests.post(
        f"http://{API_HOST}:{port}/api/extract",
        json={"url": url, "lang": ["en"]},
        timeout=30,
    )
    resp = r.json()
    job_id = resp.get("job_id")
    if not job_id:
        print(f"  [FAIL] Submission failed: {resp}")
        return False
    print(f"  Job: {job_id}")

    for i in range(MAX_POLLS):
        time.sleep(POLL_INTERVAL)
        r = requests.get(
            f"http://{API_HOST}:{port}/api/status/{job_id}", timeout=10
        )
        s = r.json()
        status = s.get("status", "unknown")
        elapsed = (i + 1) * POLL_INTERVAL

        if status == "done":
            concepts = s.get("concepts", 0)
            fmt_list = s.get("formats", [])
            has_garden = any(f.get("name") == "garden_html" for f in fmt_list)
            token_info = s.get("tokens", {})
            print(
                f"  [{elapsed}s] [OK] Completed! "
                f"Concepts: {concepts}, "
                f"Garden: {'[OK]' if has_garden else '[FAIL]'}, "
                f"Tokens: {token_info.get('total_tokens', '?')}"
            )
            if not has_garden:
                print(f"  [FAIL] Garden HTML missing")
                return False
            return True

        elif status in ("pending", "processing"):
            if i > 0 and i % 5 == 0:
                print(f"  [{elapsed}s] Still processing...")

        elif status == "error":
            print(f"  [{elapsed}s] [FAIL] Error: {s.get('error', 'unknown')}")
            return False

        else:
            print(f"  [{elapsed}s] Unexpected status: {status}")
            return False

    print("  [FAIL] Timed out waiting for extraction")
    return False


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PORT
    url = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_URL

    print(f"[SMOKE TEST] {API_HOST}:{port}")
    print(f"   URL: {url}")
    print()

    # Step 1: Health check
    print("1. Health check...")
    healthy = check_health(port)
    if not healthy:
        print("[FAIL] service not healthy")
        sys.exit(1)

    # Step 2: Extraction test
    print("2. Extraction test...")
    ok = test_extraction(port, url)
    if not ok:
        print("❌ Failed: extraction test failed")
        sys.exit(1)

    print()
    print("[OK] All smoke tests passed!")
    sys.exit(0)


if __name__ == "__main__":
    main()
