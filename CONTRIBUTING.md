# Contributing

Start from a feature branch on main. Include the behavior change, a synthetic example and the verification command in your pull request. Keep tenant authorization and provider selection on the server. Use synthetic data in every fixture and screenshot.

Run Ruff, mypy, backend integration tests and the affected web checks from [verification](docs/verification.md). Schema changes need an Alembic migration, a compatibility note and a migration test. Provider changes need an offline transport contract. Report paid or hardware tests separately, including the exact model and machine. Use the project's Apache-2.0 license for contributions.

For an ordinary defect include expected behavior, observed behavior, versions and a minimal synthetic reproduction. For a sensitive issue use the private channel described in [SECURITY.md](SECURITY.md).
