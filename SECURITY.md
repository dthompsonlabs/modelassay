# Security

## Report a problem

Please use [private vulnerability reporting](https://github.com/dthompsonlabs/modelassay/security/advisories/new) instead of a public issue. Only the latest release gets fixes.

## What is protected, and how

| Risk | Protection | Tested in |
|---|---|---|
| Another website sends requests to the app | Host, Origin and Fetch Metadata checks before any other code runs, and no cross-origin access | [`test_api_security.py`](tests/test_api_security.py) |
| The app is tricked into contacting other machines | Addresses come only from settings, local servers must be on this computer, and redirects aren't followed | [`test_config_and_cli.py`](tests/test_config_and_cli.py) |
| An API key leaks | Read from the environment, held as a secret type, and left out of the database, exports, errors and browser | [`test_api_security.py`](tests/test_api_security.py) |
| A cloud bill runs away | Each request is priced at its worst case first, and the run stops before the limit, even after a restart. Route tests share a $0.25 limit until the app restarts | [`test_runs.py`](tests/test_runs.py) |
| A model's reply attacks the page | Replies are shown as plain text, under a strict content security policy with no inline code | [`test_api_security.py`](tests/test_api_security.py) |
| A spreadsheet runs a model's reply | Cells that look like formulas are disarmed in CSV files | [`test_runs.py`](tests/test_runs.py) |
| An imported file is hostile | Size, depth, count and type limits, unknown fields refused, and code is never run from a file or a reply | [`test_api_security.py`](tests/test_api_security.py) |

## Checked on every change

- [Gitleaks](https://github.com/gitleaks/gitleaks) scans the full history for secrets.
- pip-audit and pnpm audit look for known vulnerabilities in dependencies.
- Bandit and CodeQL look for unsafe code.
- Build steps are pinned to exact versions, and jobs get the least access they need.
- Each release carries a signed record of how it was built.

## Not covered

- **There is no sign-in.** Any program running under your account can reach the app. Keep it on `127.0.0.1`, and don't expose it to a network.
- **Results aren't encrypted.** The database is a normal file in your user folder.
- **Cloud models receive your tasks.** Check the provider's terms before you send anything private.
- There has been no outside security audit.
