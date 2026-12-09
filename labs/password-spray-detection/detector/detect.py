from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path


def parse_time(value: str) -> float:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def main() -> None:
    parser = argparse.ArgumentParser(description="Transparent password-spray training detector")
    parser.add_argument("log", type=Path)
    parser.add_argument("--threshold", type=int, default=5)
    parser.add_argument("--window", type=int, default=60)
    args = parser.parse_args()
    if not args.log.exists():
        raise SystemExit("No lab telemetry found. Run the simulator first.")

    by_source: dict[str, list[dict]] = defaultdict(list)
    for line in args.log.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("event_type") == "auth_attempt" and not event.get("success"):
            by_source[str(event.get("source", "unknown"))].append(event)

    signals = 0
    print(f"Rule: >= {args.threshold} unique users from one source within {args.window}s")
    for source, events in by_source.items():
        events.sort(key=lambda item: parse_time(item["timestamp"]))
        for start, first in enumerate(events):
            window = [
                item for item in events[start:]
                if parse_time(item["timestamp"]) - parse_time(first["timestamp"]) <= args.window
            ]
            users = sorted({str(item.get("username")) for item in window})
            if len(users) >= args.threshold:
                blocked = sum(bool(item.get("blocked")) for item in window)
                print(json.dumps({
                    "signal": "PASSWORD_SPRAY",
                    "mitre": "T1110.003",
                    "source": source,
                    "unique_users": len(users),
                    "blocked_events": blocked,
                    "users": users,
                }, indent=2))
                signals += 1
                break
    if not signals:
        print("No threshold crossing detected.")
    else:
        print(f"Detected {signals} source(s). Investigate source context and affected identities.")


if __name__ == "__main__":
    main()
