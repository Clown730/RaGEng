import { contextBridge, ipcRenderer } from 'electron'

const backendArgPrefix = '--lightrag-backend-url='
const backendUrl =
  process.argv
    .find((arg) => arg.startsWith(backendArgPrefix))
    ?.slice(backendArgPrefix.length) || ''

contextBridge.exposeInMainWorld('__LIGHTRAG_CONFIG__', {
  apiPrefix: '',
  backendUrl,
  webuiPrefix: './'
})

function markElectronRoot(): void {
  if (window.location.pathname.toLowerCase().endsWith('/pet.html')) {
    return
  }
  if (document.documentElement) {
    document.documentElement.classList.add('lightrag-electron')
    return
  }
  document.addEventListener(
    'DOMContentLoaded',
    () => document.documentElement.classList.add('lightrag-electron'),
    { once: true }
  )
}

markElectronRoot()

window.addEventListener('error', (event) => {
  document.documentElement.dataset.lightragRendererError =
    event.message || 'Renderer error'
})

window.addEventListener('unhandledrejection', (event) => {
  const reason = event.reason
  document.documentElement.dataset.lightragRendererError =
    reason instanceof Error ? reason.message : String(reason)
})

function installRendererFallback(): void {
  const escapeHtml = (value: string) =>
    value.replace(/[&<>"']/g, (char) => {
      switch (char) {
        case '&':
          return '&amp;'
        case '<':
          return '&lt;'
        case '>':
          return '&gt;'
        case '"':
          return '&quot;'
        default:
          return '&#39;'
      }
    })

  window.addEventListener('DOMContentLoaded', () => {
    setTimeout(() => {
      const root = document.getElementById('root') || document.body
      if (!root || root.childElementCount > 0 || root.textContent?.trim()) {
        return
      }

      const message =
        document.documentElement.dataset.lightragRendererError ||
        'The LightRAG interface did not finish loading.'
      const safeMessage = escapeHtml(message)
      root.innerHTML = `
        <main style="min-height:100vh;display:flex;align-items:center;justify-content:center;background:#f8fafc;color:#0f172a;font-family:system-ui,-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;padding:24px;">
          <section style="width:min(420px,100%);border:1px solid #dbe3ea;border-radius:8px;background:white;padding:20px;box-shadow:0 8px 24px rgba(15,23,42,.08);">
            <h1 style="font-size:18px;line-height:1.3;margin:0 0 10px;font-weight:700;">LightRAG could not open</h1>
            <p style="font-size:14px;line-height:1.5;margin:0 0 12px;color:#475569;">${safeMessage}</p>
            <p style="font-size:13px;line-height:1.5;margin:0;color:#64748b;">Restart the app. If this keeps happening, send the desktop log from the LightRAG Desktop app data folder.</p>
          </section>
        </main>`
    }, 3500)
  })
}

installRendererFallback()

contextBridge.exposeInMainWorld('electronAPI', {
  getBackendUrl: () => ipcRenderer.invoke('lightrag:get-backend-url'),
  setBackendUrl: (value: string) =>
    ipcRenderer.invoke('lightrag:set-backend-url', value),
  checkForUpdates: () => ipcRenderer.invoke('lightrag:check-for-updates'),
  getPetManifest: () => ipcRenderer.invoke('lightrag:get-pet-manifest'),
  setPetEnabled: (enabled: boolean) =>
    ipcRenderer.invoke('lightrag:set-pet-enabled', enabled),
  setPetInteractive: (interactive: boolean) =>
    ipcRenderer.invoke('lightrag:set-pet-interactive', interactive),
  hidePetWindow: () => ipcRenderer.invoke('lightrag:hide-pet-window'),
  toggleMainWindow: () => ipcRenderer.invoke('lightrag:toggle-main-window'),
  secureStore: {
    get: (key: string) => ipcRenderer.invoke('lightrag:secure-store-get', key),
    set: (key: string, value: string) =>
      ipcRenderer.invoke('lightrag:secure-store-set', key, value),
    delete: (key: string) =>
      ipcRenderer.invoke('lightrag:secure-store-delete', key)
  }
})
