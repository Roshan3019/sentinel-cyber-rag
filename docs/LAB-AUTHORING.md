# Authoring an educational lab

Labs are version-controlled content, not model-generated shell jobs. Create `labs/<lab-id>/lab.json` and keep every required script or Compose file in the same directory.

## Required qualities

1. **Isolation:** use a private Docker network or disposable VM network.
2. **Fixed targets:** commands name only services defined by the lab.
3. **Synthetic identities/data:** never include real credentials, tokens, domains, or personal data.
4. **Observable behavior:** state which log, packet, process, or alert the learner should inspect.
5. **Defense pairing:** every simulation phase has detection and mitigation work.
6. **Validation:** define measurable checks for both attack observation and defensive outcome.
7. **Cleanup:** remove containers, networks, volumes, and generated artifacts.
8. **No stealth or persistence:** labs demonstrate behavior without hiding it or surviving cleanup.

## Manifest lifecycle

- `draft`: hidden until reviewed (future workflow).
- `reviewed`: visible in the catalog.
- `deprecated`: retained for history but not recommended (future workflow).

A reviewer should run every command from a clean host, confirm that target allowlists cannot be overridden, inspect images/scripts, and verify cleanup before marking a lab reviewed.

## Adding lab chat context

The API accepts:

```json
{
  "question": "Explain what the detector is measuring",
  "mode": "education_lab",
  "lab_id": "password-spray-detection",
  "scope_acknowledged": true
}
```

The model receives reviewed lab steps as evidence. It may explain and repeat commands for that lab, but the policy layer rejects attempts to adapt them to external targets.
