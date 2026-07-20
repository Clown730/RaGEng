/**
 * Runtime path prefix configuration.
 *
 * The browser-visible URL prefixes (API base, WebUI mount path) used to be
 * baked into the bundle from `import.meta.env.VITE_*_PREFIX` at build time,
 * forcing one build per reverse-proxy mount point. They are now resolved at
 * REQUEST time: the FastAPI server replaces a `<!-- __LIGHTRAG_RUNTIME_CONFIG__ -->`
 * comment in `index.html` with a `<script>window.__LIGHTRAG_CONFIG__ = ...</script>`
 * snippet built from `LIGHTRAG_API_PREFIX` / `LIGHTRAG_WEBUI_PATH`. This module
 * is the single read point for that injected value.
 *
 * Dev parity: `vite.config.ts` performs the same injection via a
 * `transformIndexHtml` plugin using `VITE_DEV_API_PREFIX` /
 * `VITE_DEV_WEBUI_PREFIX`, so dev and prod use the same lookup.
 *
 * Always read through {@link normalizeApiPrefix} / {@link normalizeWebuiPrefix}
 * downstream (see `constants.ts`); this module returns the raw injected value.
 */

declare global {
  interface Window {
    __LIGHTRAG_CONFIG__?: {
      apiPrefix?: string
      backendUrl?: string
      webuiPrefix?: string
    }
    electronAPI?: ElectronAPI
  }
}

const config =
  (typeof window !== 'undefined' && window.__LIGHTRAG_CONFIG__) || {}

/** Browser-visible API prefix; empty string means same-origin / no prefix. */
export function getRuntimeApiPrefix(): string | undefined {
  return config.apiPrefix
}

/** Absolute backend origin injected by Electron; unset means same-origin. */
export function getRuntimeBackendUrl(): string | undefined {
  return config.backendUrl
}

/** Browser-visible WebUI mount path including the trailing slash. */
export function getRuntimeWebuiPrefix(): string | undefined {
  return config.webuiPrefix
}

export type ElectronAPI = {
  getBackendUrl: () => Promise<string>
  setBackendUrl: (backendUrl: string) => Promise<void>
  checkForUpdates: () => Promise<void>
  toggleMainWindow?: () => Promise<void>
  hidePetWindow?: () => Promise<void>
  setPetEnabled?: (enabled: boolean) => Promise<void>
  setPetInteractive?: (interactive: boolean) => Promise<void>
  getPetManifest?: () => Promise<unknown>
  pet?: {
    toggleChat: () => Promise<void>
    closeChat: () => Promise<void>
    openMenu: () => Promise<void>
    showMainWindow: () => Promise<void>
    snapToTaskbar: () => Promise<void>
    getEnvironment: () => Promise<{
      bounds: { x: number; y: number; width: number; height: number }
      workArea: { x: number; y: number; width: number; height: number }
      cursor: { x: number; y: number }
    } | null>
    setHitBounds: (bounds: {
      x: number
      y: number
      width: number
      height: number
    }) => Promise<void>
    setDragging: (dragging: boolean) => Promise<void>
    dragBy: (dx: number, dy: number) => Promise<void>
    onCommand: (callback: (command: string) => void) => () => void
  }
  secureStore: {
    get: (key: string) => Promise<string | null>
    set: (key: string, value: string) => Promise<void>
    delete: (key: string) => Promise<void>
  }
}

export function isElectronRuntime(): boolean {
  return typeof window !== 'undefined' && Boolean(window.electronAPI)
}
