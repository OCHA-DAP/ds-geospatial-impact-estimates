/// <reference types="vite/client" />

// Deploy-target env vars (see src/config.ts). Optional: unset = classic same-origin build.
interface ImportMetaEnv {
  readonly VITE_TOKEN_URL?: string;
  readonly VITE_API_BASE?: string;
  readonly VITE_PROVIDERS?: string; // "1" on the CDA submission app build only: shows the provider link
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
