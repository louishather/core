# state: feat/2026-12-16-alexa-discovery-age

Goal (L, 2026-12-16): Alexa removal by discovery age. Auto-remove only entities Alexa
discovered < N (2 days); older ones need a manual click on the haos-vibe dashboard.

Done (WIP commit):
- discovery_log.py: Store `alexa.discovery_log`, first/last discovered per entity, entry dropped on accepted DeleteReport.
- handlers.py: Discover response records the entities it returns (only when the log exists; Cloud has none).
- services.py: `alexa.list_discovered` (unexposed_only); send_delete_report gains discovered_only, discovered_within.
- tests: test_discovery_log.py, test_delete_report.py response keys.

Next: run alexa tests locally (full checkout + uv install like the workflow), PR into alexa-labels,
then haos-vibe dashboard section + auto-remove automation (off by default).
Delete this file before merge.
