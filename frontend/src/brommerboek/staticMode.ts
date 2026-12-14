// Static (archive) build: the whole trip is baked into JSON + media files and
// served from GitHub Pages — no backend. Turned on with VITE_STATIC=1 at
// build time (see .github/workflows/pages.yml and docs/STATIC.md).
//
// In this mode every read in api.ts comes from `<base>/data/*.json`, every
// write is unreachable (nobody can log in, so canEdit is always false and
// the reaction / follow / login affordances are hidden), and nothing phones
// home.

export const STATIC = import.meta.env.VITE_STATIC === "1"

// Vite's `base` (e.g. "/" on a custom domain, "/brommerboek/" on
// <user>.github.io), always with a trailing slash.
export const BASE_PATH = import.meta.env.BASE_URL ?? "/"

export function dataUrl(name: string): string {
  return `${BASE_PATH}data/${name}`
}
