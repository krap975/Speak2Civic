# Speak2Civic

- Backend code lives in `backend/app`. Run `cd backend && python -m pytest` after installing `requirements-dev.txt`.
- Frontend code lives in `frontend`. Run `npm ci && npm run build` from that directory.
- Verify the keyless startup path using `docker compose up --build`.
- Keep automated navigation limited to explicit public HTTPS URLs. Keep forms, authentication, CAPTCHAs, payments, and submissions under user control.
- Keep browser operations and model calls behind the session privacy gate. Never capture private page data or log arbitrary browser content.
- Keep secrets in ignored local environment files. Public examples must contain placeholders only.
