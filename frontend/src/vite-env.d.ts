/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_URL: string
  // Git SHA baked in at image build; attached to crash reports.
  readonly VITE_RELEASE?: string
  // "1" = read-only archive build served as static files (staticMode.ts).
  readonly VITE_STATIC?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
