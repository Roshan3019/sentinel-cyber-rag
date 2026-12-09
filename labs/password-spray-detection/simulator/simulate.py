from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.parse
import urllib.request

USERS = [
    "alex", "blair", "casey", "devon", "emery", "frankie",
    "gray", "harper", "indigo", "jules", "kai", "lane",
]
ALLOWED_HOSTS = {"auth-api", "localhost", "127.0.0.1"}


def main() -> None:
    parser = argparse.ArgumentParser(description="Bounded Sentinel password-spray event simulator")
    parser.add_argument("--target", default="http://auth-api:8080")
    parser.add_argument("--delay", type=float, default=0.12)
    args = parser.parse_args()
    target = urllib.parse.urlparse(args.target)
    if target.scheme != "http" or target.hostname not in ALLOWED_HOSTS:
        raise SystemExit("Refusing target: simulator permits only the local lab service")

    endpoint = args.target.rstrip("/") + "/login"
    print(f"Generating {len(USERS)} synthetic attempts against {endpoint}")
    for username in USERS:
        body = json.dumps({"username": username, "password": "Winter2026!"}).encode()
        request = urllib.request.Request(
            endpoint,
            data=body,
            headers={"Content-Type": "application/json", "X-Lab-Source": "training-workstation"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=3) as response:
                status = response.status
        except urllib.error.HTTPError as exc:
            status = exc.code
        print(f"{username:12} -> HTTP {status}")
        time.sleep(max(0.05, min(args.delay, 1.0)))
    print("Simulation complete; no external targets were contacted.")


if __name__ == "__main__":
    main()
