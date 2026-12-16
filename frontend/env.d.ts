/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Base path of the HRFlow API. Public by definition: never put secrets in VITE_ variables. */
  readonly VITE_API_BASE_URL?: string
  readonly VITE_APP_ENV?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
