# Security policy

## Reporting a vulnerability

Please do not disclose exploitable security issues in a public issue.

Use GitHub's private vulnerability reporting flow for this repository:

https://github.com/nayana3333/InsightRAG-Multi-Document-Research-Assistant/security/advisories/new

Include the affected endpoint or component, reproduction steps, expected impact, and any suggested mitigation. Reports will be acknowledged after they can be reproduced and scoped.

## Secrets

Never commit `Backend/.env`, provider keys, authentication secrets, local databases, uploaded documents, or vector indexes. The repository ignore and Docker context rules exclude these files, but contributors remain responsible for checking staged changes before every commit.

If a key is exposed, revoke it at the provider and replace it immediately. Removing a secret from the latest commit does not remove it from Git history.

## What the application already does

- Passwords are hashed with PBKDF2-HMAC-SHA256 (600,000 iterations); sessions are signed, expiring JWTs with a pinned algorithm. The server refuses to start without a strong `AUTH_SECRET`.
- Every workspace, document, message and evaluation is scoped to its owner; other users' resources return `404`.
- Uploads are validated (PDF signature, size, page count, encryption) and stored under generated names, never the client's filename.
- Sliding-window rate limits protect registration, login, upload and generation.
- Responses carry a strict Content-Security-Policy, `X-Frame-Options`, `nosniff` and, over HTTPS, HSTS. Answers are rendered as React nodes, never raw HTML.
- The container runs as an unprivileged user.

## Production considerations

The default configuration targets a single instance. For larger deployments add managed secret storage, an approved model-provider retention policy, Qdrant authentication, a shared database, Redis-backed rate limits, centralised logging and backups.
