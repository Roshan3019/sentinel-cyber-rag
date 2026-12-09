# Security model

## Supported use

Sentinel supports defensive analysis and isolated, authorized educational labs. A statement of general authorization is not treated as permission to interact with unspecified systems. Operational scope is encoded in each reviewed lab manifest.

## Controls

- No shell, browser automation, scanner, exploitation framework, or remote administration tool is connected to the chat model.
- The API never accepts a command to execute or a user-provided lab target.
- Lab commands are repository-owned content and exposed read-only.
- Uploaded files are data, not instructions; generation prompts explicitly enforce that boundary.
- Full source content and prompts are not copied into audit events.
- The server has no authentication and defaults to loopback deployment guidance.

## Deployment checklist

Before multi-user or network deployment, add OIDC, RBAC, TLS, CSRF protection, rate limits, upload malware scanning/content disarm, parser sandboxing, encrypted storage, secret management, per-project data isolation, retention rules, and tamper-evident audit export.

## Reporting

Treat parser crashes, cross-project data disclosure, prompt-to-command execution, arbitrary target substitution, citation confusion, and policy bypasses as security defects.
