# Contributing to V4Invest

Thanks for helping. Read [AGENTS.md](AGENTS.md) (rules for people and coding agents) and the docs it lists first.

## Workflow

1. Open or pick an issue; keep one concern per pull request.
2. Branch from `main`, make the smallest coherent change, and update the docs it affects in the same PR.
3. Run the offline tests (standard library only, Python 3.11+):
   ```sh
   python -m unittest discover -s tests -v
   ```
4. In the PR description say what changed, what you tested (commands and results), what you did not test, and risks.

## Rules that matter most

- **Synthetic data only** in tests and fixtures. Do not commit real provider payloads, credentials, personal
  holdings or databases.
- **Missing is not zero**; use exact decimals and keep provenance (source, URL, observed and published times).
- **No new network source** without a rights/terms review; sources stay disabled in `config/sources.json` until
  reviewed. Never bypass logins, CAPTCHAs or rate limits.
- **No paid services or heavy dependencies** without the maintainer's approval.
- UI changes: check Persian RTL, light and dark, phone and desktop, keyboard use.

By contributing you agree that your contributions are licensed under the [Apache-2.0 license](LICENSE).
Security issues: see [SECURITY.md](SECURITY.md).
