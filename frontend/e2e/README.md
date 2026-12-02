# Browser acceptance checks

These tests exercise the real local FastAPI application, saved dataset models, SSE, and simulator. They require the supplied dataset and freshly trained artifacts rather than mocked API responses.

1. Run the backend on `http://127.0.0.1:8000` with an isolated test SQLite database when preserving an existing demo database matters.
2. From `frontend`, run `npm ci`, `npx playwright install chromium`, and `npm run build`.
3. Run `npm run test:e2e`. Playwright starts and stops the production frontend automatically. An already running frontend on port 3000 can be reused.

The ten checks cover desktop and mobile navigation, topology connections and inspection, CPU/memory inference and model plots, crash recovery timelines, atomic settings validation, and seeded controller comparisons. Each browser context creates its own session. Successful topology, settings, and comparison screenshots are saved under `test-results`; failures also retain traces and screenshots. Unit tests run separately with `npm test`.
