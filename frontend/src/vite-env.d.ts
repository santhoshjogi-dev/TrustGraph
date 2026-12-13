/// <reference types="vite/client" />

/** Base URL of the TrustGraph API when it is NOT served behind the same
 * origin as the frontend (dev uses the Vite /api proxy, so this is unset).
 * Set it at build time, e.g. `VITE_API_BASE_URL=https://api.example.com npm run build`.
 * See src/api/client.ts and .env.example. */
interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
