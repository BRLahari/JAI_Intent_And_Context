"""Opt-in regression runner against a disposable QA environment.

Fixture: JSON array of {"name": str, "flow_id": str, "payload": object,
"checks": [{"path": [key or index, ...], "equals": JSON value}]}.
Use only approved read-only flows and independently verified expected values.
No response bodies, API keys, or business values are printed.
"""
import argparse
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from uuid import UUID

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("fixtures", type=Path)
    parser.add_argument("--confirm-read-only-qa", action="store_true", required=True)
    args = parser.parse_args()
    base = os.environ["JAI_QA_URL"].rstrip("/")
    if urlsplit(base).scheme not in ("http", "https"):
        raise ValueError("Expected HTTP(S) QA URL")
    key = os.environ["JAI_QA_API_KEY"]
    cases = json.loads(args.fixtures.read_text())
    if not isinstance(cases, list) or not cases:
        raise ValueError("At least one approved fixture required")
    failed = 0
    for index, case in enumerate(cases, 1):
        try:
            flow = str(UUID(case["flow_id"]))
            checks = case["checks"]
            if not checks:
                raise ValueError("Missing expected checks")
            req = Request(f"{base}/api/v1/run/{flow}", data=json.dumps(case["payload"]).encode(),
                          headers={"Content-Type":"application/json","x-api-key":key}, method="POST")
            with urlopen(req, timeout=120) as response:
                body = json.load(response)
            for check in checks:
                actual = body
                for part in check["path"]:
                    actual = actual[part]
                if actual != check["equals"]:
                    raise AssertionError("Expected value mismatch")
            print(f"PASS: fixture {index}")
        except Exception as exc:
            print(f"FAIL: fixture {index} ({type(exc).__name__})")
            failed += 1
    print(f"Passed {len(cases)-failed}/{len(cases)}")
    return int(bool(failed))

if __name__ == "__main__":
    sys.exit(main())
