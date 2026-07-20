import { isElectronRuntime } from '@/lib/runtimeConfig'

const ACCESS_TOKEN_KEY = 'LIGHTRAG-API-TOKEN'
const REFRESH_TOKEN_KEY = 'LIGHTRAG-REFRESH-TOKEN'

let electronAccessToken: string | null = null

export function getAccessToken(): string | null {
  if (isElectronRuntime()) {
    return electronAccessToken
  }
  return localStorage.getItem(ACCESS_TOKEN_KEY)
}

export function setAccessToken(token: string): void {
  if (isElectronRuntime()) {
    electronAccessToken = token
    localStorage.removeItem(ACCESS_TOKEN_KEY)
    return
  }
  localStorage.setItem(ACCESS_TOKEN_KEY, token)
}

export function clearAccessToken(): void {
  electronAccessToken = null
  localStorage.removeItem(ACCESS_TOKEN_KEY)
}

export async function getRefreshToken(): Promise<string | null> {
  if (!isElectronRuntime()) {
    return localStorage.getItem(REFRESH_TOKEN_KEY)
  }
  return window.electronAPI?.secureStore.get(REFRESH_TOKEN_KEY) ?? null
}

export async function setRefreshToken(token: string): Promise<void> {
  if (!isElectronRuntime()) {
    localStorage.setItem(REFRESH_TOKEN_KEY, token)
    return
  }
  await window.electronAPI?.secureStore.set(REFRESH_TOKEN_KEY, token)
}

export async function clearRefreshToken(): Promise<void> {
  localStorage.removeItem(REFRESH_TOKEN_KEY)
  if (isElectronRuntime()) {
    await window.electronAPI?.secureStore.delete(REFRESH_TOKEN_KEY)
  }
}
