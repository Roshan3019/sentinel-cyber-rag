# Password Spray: Simulate, Detect, Defend

A deliberately bounded Docker lab that generates synthetic authentication failures, detects identity fan-out, enables a rate-limiting control, validates the result, and removes all artifacts.

## Safety boundary

- The authentication API has no published host port.
- The Compose network is marked `internal`.
- The simulator rejects hosts other than `auth-api`, `localhost`, and `127.0.0.1`.
- All usernames, passwords, sessions, and logs are synthetic.
- No credential tool, stealth, persistence, or external interaction is used.

Follow the reviewed steps in Sentinel's **Labs** screen. To clean up at any point:

```bash
docker compose down --volumes --remove-orphans
```
