# Security policy

V4Invest is a research prototype. It holds no customer accounts, credentials or brokerage access, and it never
submits orders.

## Reporting a vulnerability

Please report privately through **GitHub → Security → Report a vulnerability** on this repository
(private vulnerability reporting). Do not open a public issue for a security problem. Include steps to reproduce
and the affected file or endpoint. You should get a first answer within a few days.

## Scope and safeguards

- **Secrets and private data never belong in Git:** tokens, `.env` files, local databases (`*.sqlite3`),
  portfolios and exports are ignored by `.gitignore`. Secret scanning with push protection is enabled.
- **Network collection is gated:** `collect` refuses any source unless `config/sources.json` marks it both
  `enabled` and `access_terms_verified`.
- **Web demo** (`python -m v4invest.web`): binds to `127.0.0.1`, opens the database read-only, rejects requests
  whose `Host` header is not the address it serves (DNS-rebinding defence), limits query length, does not log
  queries, inserts all server text with `textContent`, and sends a strict Content Security Policy. It has no
  authentication or TLS and must not be exposed to the internet as is.
- **CI** runs with `contents: read` permissions and never uses repository secrets for pull requests.
- **Retrieved content is untrusted data**, never instructions; see `AGENTS.md`.

## Supported versions

Only the `main` branch is maintained.
