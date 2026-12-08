# Contributing

Keep changes small, tested, and tied to a clear retrieval, security, product or operational outcome.

## Workflow

1. Branch from `main`.
2. `cp Backend/.env.example Backend/.env` and keep credentials local.
3. Make the smallest change that solves the problem and add or update tests.
4. Run the checks below before opening a pull request.

```bash
cd Backend
pip install -r requirements-dev.txt
ruff check . && ruff format --check .
pytest -q

cd ../Frontend
npm ci
npm run lint
npm run build
npm run test:e2e
```

Tests use the offline hash embeddings and a fake OpenRouter server, so they need no network or API key.

## Pull requests

Explain the problem, the chosen design and its trade-offs, how you verified it, and any configuration, privacy or deployment impact.

Do not commit uploaded PDFs, databases, generated reports, build output, environment files, or screenshots that show private data.
