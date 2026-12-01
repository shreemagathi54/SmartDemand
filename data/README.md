# data/

Created at runtime. **Contents are never committed to Git.**

- `demo/` — demo database (rebuilt from the seeded generator; safe to reset)
- `real/` — the shop's real database; never reset by the app
- each has `backups/` and `logs/`

Tests never use this folder; they use temporary directories (DECISION_LOG D-004).
