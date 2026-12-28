# Frontend contributor notes

This directory is a React, TypeScript, Vite, and Tailwind CSS application. Use
the scripts in `package.json`; do not use Next.js commands or conventions.

- Keep backend requests in `src/api/client.ts` and model existing response
  contracts in `src/api/types.ts`.
- Use only routes and response fields implemented by the FastAPI backend.
  Production views must use the API client rather than mock records.
- Keep authorization, ownership, capability, and permission enforcement on the
  backend; the frontend may guide users but must not replace server validation.
- Run `npm test`, `npm run lint`, and `npm run build` from this directory after
  frontend changes.
