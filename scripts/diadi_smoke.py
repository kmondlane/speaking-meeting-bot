"""Check a deployed Diadi from the outside, without signing in or spending anything.

    python scripts/diadi_smoke.py https://<web address> https://<backend address>

It checks that both services answer, the web app forwards /api to the
backend, the web app sends its security headers, and the backend hides the
bot API and docs. It sends no email, starts no talk and needs no keys.
Exit code 0 means every check passed.
"""

import json
import ssl
import sys
import urllib.error
import urllib.request

HEADERS = {
    "x-frame-options": "DENY",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "content-security-policy": "frame-ancestors 'none'",
}
HIDDEN = ["/docs", "/openapi.json", "/redoc", "/bots", "/personas", "/health/detailed"]


def fetch(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "diadi-smoke"})
    try:
        with urllib.request.urlopen(req, timeout=20, context=ssl.create_default_context()) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def main(web: str, backend: str) -> int:
    web, backend = web.rstrip("/"), backend.rstrip("/")
    results = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append(ok)
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""))

    code, _, body = fetch(f"{backend}/health")
    status = json.loads(body).get("status") if code == 200 else None
    check("backend /health answers ok", status == "ok", f"HTTP {code}")

    code, _, body = fetch(f"{web}/api/health")
    status = json.loads(body).get("status") if code == 200 else None
    check("web app forwards /api to the backend", status == "ok", f"HTTP {code}")

    code, headers, _ = fetch(f"{web}/hub")
    check("web app serves /hub", code == 200, f"HTTP {code}")
    for name, want in HEADERS.items():
        got = headers.get(name, "")
        check(f"web header {name}", want.lower() in got.lower(), f"got {got!r}")

    for path in HIDDEN:
        code, _, _ = fetch(f"{backend}{path}")
        check(f"backend hides {path}", code == 404, f"HTTP {code}")

    failed = results.count(False)
    print(f"\n{len(results) - failed} of {len(results)} checks passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1], sys.argv[2]))
