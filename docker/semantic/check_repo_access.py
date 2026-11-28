"""Check private repository access without printing credentials or response bodies."""
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

token = os.environ.get("JAI_REPO_TOKEN", "").strip()
if not token:
    sys.exit("FAIL: JAI_SEMANTIC_REPO_TOKEN is missing or empty.")
print("PASS: JAI_SEMANTIC_REPO_TOKEN is present", flush=True)
failed = False
for repo in ("JAI-sqlvalidator", "JAI-ResultInspector", "JAI-SQLGen"):
    request = Request(
        f"https://api.github.com/repos/Srujan-DiagonalMatrix/{repo}/commits/HEAD",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urlopen(request, timeout=20) as response:
            if response.status != 200:
                raise RuntimeError("Unexpected status")
        print(f"PASS: read access to {repo}", flush=True)
    except HTTPError as exc:
        print(f"FAIL: {repo} HTTP {exc.code}; check token Contents permission and repository selection.", flush=True)
        failed = True
    except (URLError, TimeoutError, RuntimeError) as exc:
        print(f"FAIL: {repo} connection check ({type(exc).__name__})", flush=True)
        failed = True
sys.exit(1 if failed else 0)
