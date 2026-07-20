import { useState } from 'react'
import { Card, CardContent, CardHeader } from '@/components/ui/Card'
import Input from '@/components/ui/Input'
import Button from '@/components/ui/Button'
import { ZapIcon } from 'lucide-react'

// ponytail: full app relaunch on save (main.ts) instead of hot-swapping axios
// baseURL at runtime — backendBaseUrl is a load-time const, relaunch is simplest.
const ElectronBackendSetup = () => {
  const [url, setUrl] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const trimmed = url.trim()
    if (!trimmed) {
      setError('Backend URL is required')
      return
    }
    setSaving(true)
    setError('')
    try {
      await window.electronAPI?.setBackendUrl(trimmed)
    } catch (err) {
      setSaving(false)
      setError(err instanceof Error ? err.message : 'Failed to save backend URL')
    }
  }

  return (
    <div className="flex h-screen w-screen items-center justify-center">
      <Card className="w-full max-w-sm">
        <CardHeader className="flex flex-row items-center gap-2">
          <ZapIcon className="size-5 text-emerald-400" />
          <span className="font-bold">Connect to LightRAG Backend</span>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="flex flex-col gap-3">
            <p className="text-sm text-muted-foreground">
              Enter the backend URL (e.g. your Cloudflare Tunnel address).
            </p>
            <Input
              autoFocus
              placeholder="https://your-tunnel.trycloudflare.com"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              disabled={saving}
            />
            {error && <p className="text-sm text-destructive">{error}</p>}
            <Button type="submit" disabled={saving}>
              {saving ? 'Restarting...' : 'Save and Continue'}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}

export default ElectronBackendSetup
