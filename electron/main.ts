import {
  app,
  BrowserWindow,
  Menu,
  Tray,
  ipcMain,
  nativeImage,
  type Rectangle,
  safeStorage,
  session,
  screen
} from 'electron'
import { autoUpdater } from 'electron-updater'
import type { Dirent } from 'fs'
import fs from 'fs/promises'
import path from 'path'
import { pathToFileURL } from 'url'

type AppConfig = {
  backendUrl?: string
  petEnabled?: boolean
  petAssetRoot?: string
  mainWindowLayoutVersion?: number
  mainWindowBounds?: {
    width: number
    height: number
    x?: number
    y?: number
  }
}

const configFileName = 'desktop-config.json'
const secureStoreFileName = 'secure-store.json'
function bundledPetAssetRoot(): string {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, 'pet', 'assets', 'vpet', 'vup')
  }
  return path.resolve(__dirname, '..', 'pet', 'assets', 'vpet', 'vup')
}
const petAnimationDirectories = [
  ['Default', 'Nomal'],
  ['IDEL', 'aside', 'Nomal'],
  ['IDEL', 'Boring', 'B_Nomal'],
  ['IDEL', 'yawning', 'Nomal'],
  ['Touch_Head', 'B_Nomal'],
  ['Raise', 'Raised_Dynamic', 'Nomal'],
  ['Raise', 'Raised_Static', 'A_Nomal'],
  ['Raise', 'Raised_Static', 'B_Nomal'],
  ['Raise', 'Raised_Static', 'C_Nomal'],
  ['MOVE', 'walk.left'],
  ['MOVE', 'walk.right'],
  ['MOVE', 'fall.left'],
  ['MOVE', 'fall.right'],
  ['BDay'],
  ['Drink'],
  ['Eat'],
  ['Gift'],
  ['LevelUP'],
  ['Music'],
  ['Pinch'],
  ['Say'],
  ['Shutdown'],
  ['SideHide_Left_Main'],
  ['SideHide_Left_Rise'],
  ['SideHide_Right_Main'],
  ['SideHide_Right_Rise'],
  ['Sleep'],
  ['StartUP'],
  ['State'],
  ['Switch'],
  ['Think'],
  ['Touch_Body'],
  ['WORK']
]
let mainWindow: BrowserWindow | null = null
let petWindow: BrowserWindow | null = null
let tray: Tray | null = null
let isQuitting = false
const mainWindowLayoutVersion = 5
const compactWindowMargin = 8
const mainWindowCornerRadius = 22

function desktopLogPath(): string {
  return path.join(app.getPath('userData'), 'desktop.log')
}

async function appendDesktopLog(message: string): Promise<void> {
  try {
    await fs.mkdir(path.dirname(desktopLogPath()), { recursive: true })
    await fs.appendFile(
      desktopLogPath(),
      `[${new Date().toISOString()}] ${message}\n`,
      'utf8'
    )
  } catch {
    // Logging must never block startup.
  }
}

function configPath(): string {
  return path.join(app.getPath('userData'), configFileName)
}

function secureStorePath(): string {
  return path.join(app.getPath('userData'), secureStoreFileName)
}

async function readJsonFile<T extends Record<string, unknown>>(
  filePath: string
): Promise<T> {
  try {
    const raw = await fs.readFile(filePath, 'utf8')
    return JSON.parse(raw) as T
  } catch (error) {
    const code = (error as NodeJS.ErrnoException).code
    if (code === 'ENOENT') {
      return {} as T
    }
    throw error
  }
}

async function writeJsonFile(
  filePath: string,
  value: Record<string, unknown>
): Promise<void> {
  await fs.mkdir(path.dirname(filePath), { recursive: true })
  await fs.writeFile(filePath, JSON.stringify(value, null, 2), 'utf8')
}

async function getBackendUrl(): Promise<string> {
  const config = await readJsonFile<AppConfig>(configPath())
  const bundledBackendUrl = await readBundledBackendUrl()

  if (app.isPackaged) {
    return (
      bundledBackendUrl ||
      config.backendUrl ||
      process.env.LIGHTRAG_PUBLIC_BACKEND_URL ||
      process.env.VITE_BACKEND_URL ||
      ''
    )
  }

  return (
    config.backendUrl ||
    process.env.LIGHTRAG_PUBLIC_BACKEND_URL ||
    process.env.VITE_BACKEND_URL ||
    bundledBackendUrl ||
    ''
  )
}

async function readBundledBackendUrl(): Promise<string> {
  const candidates = app.isPackaged
    ? [
        path.join(process.resourcesPath, 'backend-url.txt'),
        path.join(app.getAppPath(), 'backend-url.txt')
      ]
    : [
        path.resolve(__dirname, '..', '..', 'dist-electron', 'backend-url.txt'),
        path.resolve(__dirname, '..', '..', '.cloudflare-tunnel-url')
      ]

  for (const candidate of candidates) {
    try {
      const value = (await fs.readFile(candidate, 'utf8')).trim()
      if (value) {
        return value.replace(/\/+$/, '')
      }
    } catch {
      continue
    }
  }

  return ''
}

async function setBackendUrl(backendUrl: string): Promise<void> {
  const trimmed = backendUrl.trim().replace(/\/+$/, '')
  const config = await readJsonFile<AppConfig>(configPath())
  await writeJsonFile(configPath(), { ...config, backendUrl: trimmed })
}

function defaultMainWindowBounds(): {
  width: number
  height: number
  x: number
  y: number
} {
  const display = screen.getPrimaryDisplay()
  const workArea = display.workArea
  const width = Math.min(420, workArea.width - compactWindowMargin * 2)
  const height = Math.min(700, workArea.height - compactWindowMargin * 2)
  return {
    width,
    height,
    x: workArea.x + workArea.width - width - compactWindowMargin,
    y: workArea.y + workArea.height - height - compactWindowMargin
  }
}

function normalizeWindowBounds(
  bounds: AppConfig['mainWindowBounds'],
  layoutVersion: AppConfig['mainWindowLayoutVersion']
): ReturnType<typeof defaultMainWindowBounds> {
  const fallback = defaultMainWindowBounds()
  if (!bounds || layoutVersion !== mainWindowLayoutVersion) {
    return fallback
  }

  const display = screen.getDisplayMatching({
    x: bounds.x ?? fallback.x,
    y: bounds.y ?? fallback.y,
    width: bounds.width,
    height: bounds.height
  })
  const workArea = display.workArea
  const width = Math.max(380, Math.min(bounds.width, workArea.width))
  const height = Math.max(620, Math.min(bounds.height, workArea.height))
  const x = Math.max(
    workArea.x,
    Math.min(bounds.x ?? fallback.x, workArea.x + workArea.width - width)
  )
  const y = Math.max(
    workArea.y,
    Math.min(bounds.y ?? fallback.y, workArea.y + workArea.height - height)
  )

  return { width, height, x, y }
}

function roundedWindowShape(
  width: number,
  height: number,
  radius: number
): Rectangle[] {
  const safeRadius = Math.max(
    0,
    Math.min(radius, Math.floor(width / 2), Math.floor(height / 2))
  )

  if (safeRadius === 0) {
    return [{ x: 0, y: 0, width, height }]
  }

  const rects: Rectangle[] = []
  let currentInset = -1
  let currentY = 0
  let currentHeight = 0

  const pushCurrent = () => {
    if (currentHeight > 0) {
      rects.push({
        x: currentInset,
        y: currentY,
        width: width - currentInset * 2,
        height: currentHeight
      })
    }
  }

  for (let y = 0; y < height; y += 1) {
    const topDistance = y < safeRadius ? safeRadius - y - 0.5 : 0
    const bottomDistance =
      y >= height - safeRadius ? y - (height - safeRadius) + 0.5 : 0
    const distance = Math.max(topDistance, bottomDistance)
    const inset =
      distance > 0
        ? Math.ceil(
            safeRadius - Math.sqrt(safeRadius * safeRadius - distance * distance)
          )
        : 0

    if (inset !== currentInset) {
      pushCurrent()
      currentInset = inset
      currentY = y
      currentHeight = 1
    } else {
      currentHeight += 1
    }
  }

  pushCurrent()
  return rects
}

function applyMainWindowShape(): void {
  if (!mainWindow || mainWindow.isDestroyed()) {
    return
  }

  const { width, height } = mainWindow.getBounds()
  mainWindow.setShape(roundedWindowShape(width, height, mainWindowCornerRadius))
}

async function saveMainWindowBounds(): Promise<void> {
  if (
    !app.isPackaged ||
    !mainWindow ||
    mainWindow.isDestroyed() ||
    mainWindow.isMinimized()
  ) {
    return
  }
  const config = await readJsonFile<AppConfig>(configPath())
  await writeJsonFile(configPath(), {
    ...config,
    mainWindowLayoutVersion,
    mainWindowBounds: mainWindow.getBounds()
  })
}

async function isPathDirectory(directoryPath: string): Promise<boolean> {
  try {
    return (await fs.stat(directoryPath)).isDirectory()
  } catch {
    return false
  }
}

async function getPetEnabled(): Promise<boolean> {
  const config = await readJsonFile<AppConfig>(configPath())
  return config.petEnabled !== false
}

async function setPetEnabled(enabled: boolean): Promise<void> {
  const config = await readJsonFile<AppConfig>(configPath())
  await writeJsonFile(configPath(), { ...config, petEnabled: enabled })
}

async function getPetAssetRoot(): Promise<string> {
  const config = await readJsonFile<AppConfig>(configPath())
  const candidates = [
    config.petAssetRoot,
    process.env.LIGHTRAG_VPET_ASSET_ROOT,
    bundledPetAssetRoot(),
    path.resolve(__dirname, '..', 'pet', 'assets', 'vpet', 'vup')
  ].filter((candidate): candidate is string => Boolean(candidate))

  for (const candidate of candidates) {
    if (await isPathDirectory(candidate)) {
      return candidate
    }
  }

  return bundledPetAssetRoot()
}

async function getSecureValue(key: string): Promise<string | null> {
  const store = await readJsonFile<Record<string, string>>(secureStorePath())
  const encrypted = store[key]
  if (!encrypted) {
    return null
  }

  const buffer = Buffer.from(encrypted, 'base64')
  if (safeStorage.isEncryptionAvailable()) {
    return safeStorage.decryptString(buffer)
  }
  return buffer.toString('utf8')
}

async function setSecureValue(key: string, value: string): Promise<void> {
  const store = await readJsonFile<Record<string, string>>(secureStorePath())
  const buffer = safeStorage.isEncryptionAvailable()
    ? safeStorage.encryptString(value)
    : Buffer.from(value, 'utf8')
  store[key] = buffer.toString('base64')
  await writeJsonFile(secureStorePath(), store)
}

async function deleteSecureValue(key: string): Promise<void> {
  const store = await readJsonFile<Record<string, string>>(secureStorePath())
  delete store[key]
  await writeJsonFile(secureStorePath(), store)
}

async function createMainWindow(): Promise<void> {
  const backendUrl = await getBackendUrl()
  const config = await readJsonFile<AppConfig>(configPath())
  const preloadPath = path.join(__dirname, 'preload.js')
  const bounds = app.isPackaged
    ? normalizeWindowBounds(
        config.mainWindowBounds,
        config.mainWindowLayoutVersion
      )
    : defaultMainWindowBounds()

  mainWindow = new BrowserWindow({
    ...bounds,
    minWidth: 380,
    minHeight: 620,
    show: false,
    frame: false,
    transparent: true,
    backgroundColor: '#00000000',
    hasShadow: false,
    resizable: true,
    autoHideMenuBar: true,
    icon: appWindowIconPath(),
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      preload: preloadPath,
      additionalArguments: [`--lightrag-backend-url=${backendUrl}`]
    }
  })

  mainWindow.on('close', (event) => {
    if (isQuitting) {
      return
    }
    event.preventDefault()
    mainWindow?.hide()
  })

  mainWindow.on('closed', () => {
    mainWindow = null
  })
  applyMainWindowShape()
  mainWindow.on('resize', applyMainWindowShape)
  if (app.isPackaged) {
    mainWindow.on('resize', () => {
      saveMainWindowBounds().catch(console.error)
    })
    mainWindow.on('move', () => {
      saveMainWindowBounds().catch(console.error)
    })
  }

  mainWindow.webContents.on('console-message', (_event, level, message) => {
    appendDesktopLog(`renderer console[${level}]: ${message}`)
  })
  mainWindow.webContents.on(
    'did-fail-load',
    (_event, errorCode, errorDescription, validatedURL) => {
      appendDesktopLog(
        `main window failed to load ${validatedURL}: ${errorCode} ${errorDescription}`
      )
    }
  )
  mainWindow.webContents.on('render-process-gone', (_event, details) => {
    appendDesktopLog(`renderer process gone: ${JSON.stringify(details)}`)
  })
  mainWindow.webContents.on('did-finish-load', () => {
    appendDesktopLog('main window finished loading')
  })

  if (app.isPackaged && backendUrl) {
    await session.defaultSession.clearCache()
    const webuiUrl = `${backendUrl.replace(/\/+$/, '')}/webui/?desktop=${Date.now()}`
    appendDesktopLog(`loading remote WebUI: ${webuiUrl}`)
    await mainWindow.loadURL(webuiUrl)
    return
  }

  const indexHtml = await resolveDevWebuiIndexHtml()
  appendDesktopLog(`loading bundled WebUI: ${indexHtml}`)
  await mainWindow.loadFile(indexHtml)
}

async function resolveDevWebuiIndexHtml(): Promise<string> {
  const candidates = [
    path.resolve(__dirname, '..', '..', 'lightrag', 'api', 'webui', 'index.html'),
    path.resolve(__dirname, '..', '..', 'dist-electron', 'webui', 'index.html')
  ]

  for (const candidate of candidates) {
    try {
      await fs.access(candidate)
      return candidate
    } catch {
      continue
    }
  }

  return candidates[0]
}

function petHtmlPath(): string {
  if (app.isPackaged) {
    return path.join(app.getAppPath(), 'pet', 'pet.html')
  }
  return path.resolve(__dirname, '..', 'pet', 'pet.html')
}

async function createPetWindow(): Promise<void> {
  if (petWindow && !petWindow.isDestroyed()) {
    petWindow.show()
    return
  }

  const display = screen.getPrimaryDisplay()
  const { x, y, width, height } = display.workArea

  petWindow = new BrowserWindow({
    title: 'LightRAG Pet',
    width,
    height,
    x,
    y,
    show: false,
    frame: false,
    transparent: true,
    resizable: false,
    minimizable: false,
    maximizable: false,
    fullscreenable: false,
    movable: true,
    focusable: false,
    skipTaskbar: true,
    alwaysOnTop: true,
    hasShadow: false,
    type: process.platform === 'darwin' ? 'panel' : 'toolbar',
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      preload: path.join(__dirname, 'preload.js')
    }
  })

  petWindow.setSkipTaskbar(true)
  petWindow.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true })
  petWindow.setAlwaysOnTop(true, 'screen-saver')
  petWindow.setIgnoreMouseEvents(true, { forward: true })
  petWindow.on('closed', () => {
    petWindow = null
  })
  petWindow.webContents.on('console-message', (_event, level, message) => {
    appendDesktopLog(`pet console[${level}]: ${message}`)
  })
  petWindow.webContents.on('did-fail-load', (_event, code, description, url) => {
    appendDesktopLog(`pet failed to load ${url}: ${code} ${description}`)
  })

  await petWindow.loadFile(petHtmlPath())
  petWindow.showInactive()
}

function showPetWindow(): void {
  createPetWindow().catch(console.error)
}

function hidePetWindow(): void {
  petWindow?.hide()
}

async function collectPetAnimations(root: string): Promise<
  Array<{
    id: string
    label: string
    frames: Array<{ src: string; duration: number }>
  }>
> {
  const animations = new Map<string, Array<{ src: string; duration: number }>>()

  async function visit(directory: string): Promise<void> {
    let entries: Dirent[]
    try {
      entries = await fs.readdir(directory, { withFileTypes: true })
    } catch {
      return
    }

    const imageEntries = entries
      .filter((entry) => entry.isFile() && entry.name.toLowerCase().endsWith('.png'))
      .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }))

    if (imageEntries.length > 0) {
      const relativeDirectory = path.relative(root, directory)
      const id = relativeDirectory.split(path.sep).join('/')
      animations.set(
        id,
        imageEntries.map((entry) => {
          const durationMatch = entry.name.match(/_(\d+)\.png$/)
          return {
            src: pathToFileURL(path.join(directory, entry.name)).toString(),
            duration: durationMatch ? Number(durationMatch[1]) : 125
          }
        })
      )
    }

    await Promise.all(
      entries
        .filter((entry) => entry.isDirectory())
        .map((entry) => visit(path.join(directory, entry.name)))
    )
  }

  for (const animationDirectory of petAnimationDirectories) {
    await visit(path.join(root, ...animationDirectory))
  }

  return Array.from(animations.entries())
    .map(([id, frames]) => ({
      id,
      label: id.split('/').slice(-3).join(' / '),
      frames
    }))
    .sort((a, b) => a.id.localeCompare(b.id))
}

function appLogoDir(): string {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, 'logo')
  }
  return path.resolve(__dirname, '..', '..', 'resources', 'Logo')
}

// Windows icon slots are square; the source logo is 1536x1024, so the
// stretched-looking tray/taskbar icon needs a square-padded variant.
function appWindowIconPath(): string {
  return path.join(appLogoDir(), '9e_Logo.ico')
}

function appTrayIconPath(): string {
  return path.join(appLogoDir(), '9e_Logo_square.png')
}

function createTray(): void {
  if (tray) {
    return
  }

  const icon = nativeImage.createFromPath(appTrayIconPath()).resize({ width: 32, height: 32 })

  tray = new Tray(icon)
  tray.setToolTip('LightRAG Desktop')
  tray.setContextMenu(
    Menu.buildFromTemplate([
      {
        label: 'Show LightRAG',
        click: showMainWindow
      },
      {
        label: 'Show Desktop Pet',
        click: showPetWindow
      },
      {
        label: 'Hide Desktop Pet',
        click: hidePetWindow
      },
      { type: 'separator' },
      {
        label: 'Quit',
        click: () => {
          app.quit()
        }
      }
    ])
  )
}

function showMainWindow(): void {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.show()
    mainWindow.focus()
  } else {
    createMainWindow().catch(console.error)
  }
}

function toggleMainWindow(): void {
  if (!mainWindow || mainWindow.isDestroyed()) {
    createMainWindow()
      .then(() => {
        mainWindow?.show()
        mainWindow?.focus()
      })
      .catch(console.error)
    return
  }

  if (mainWindow.isVisible() && !mainWindow.isMinimized()) {
    mainWindow.hide()
    return
  }

  if (mainWindow.isMinimized()) {
    mainWindow.restore()
  }
  mainWindow.show()
  mainWindow.focus()
}

ipcMain.handle('lightrag:get-backend-url', getBackendUrl)
ipcMain.handle('lightrag:set-backend-url', async (_event, backendUrl: string) => {
  await setBackendUrl(backendUrl)
  // ponytail: backendBaseUrl is a load-time const in the webui bundle;
  // relaunch is simplest way to pick up the new value everywhere.
  app.relaunch()
  app.exit()
})
ipcMain.handle('lightrag:secure-store-get', (_event, key: string) =>
  getSecureValue(key)
)
ipcMain.handle(
  'lightrag:secure-store-set',
  (_event, key: string, value: string) => setSecureValue(key, value)
)
ipcMain.handle('lightrag:secure-store-delete', (_event, key: string) =>
  deleteSecureValue(key)
)
ipcMain.handle('lightrag:check-for-updates', () =>
  autoUpdater.checkForUpdatesAndNotify()
)
ipcMain.handle('lightrag:get-pet-manifest', async () => {
  const assetRoot = await getPetAssetRoot()
  appendDesktopLog(`pet asset root: ${assetRoot}`)
  return {
    assetRoot,
    animations: await collectPetAnimations(assetRoot)
  }
})
ipcMain.handle('lightrag:set-pet-enabled', async (_event, enabled: boolean) => {
  await setPetEnabled(enabled)
  if (enabled) {
    await createPetWindow()
  } else {
    petWindow?.close()
  }
})
ipcMain.handle(
  'lightrag:set-pet-interactive',
  (event, interactive: boolean) => {
    const sourceWindow = BrowserWindow.fromWebContents(event.sender)
    if (!sourceWindow || sourceWindow !== petWindow) {
      return
    }
    sourceWindow.setIgnoreMouseEvents(!interactive, { forward: true })
  }
)
ipcMain.handle('lightrag:hide-pet-window', () => {
  hidePetWindow()
})
ipcMain.handle('lightrag:toggle-main-window', () => {
  toggleMainWindow()
})

app.whenReady().then(async () => {
  Menu.setApplicationMenu(null)
  await createMainWindow()
  if (await getPetEnabled()) {
    await createPetWindow()
  }
  createTray()
  autoUpdater.checkForUpdatesAndNotify().catch(() => undefined)

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createMainWindow().catch(console.error)
    }
  })
})

app.on('before-quit', () => {
  isQuitting = true
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit()
  }
})
