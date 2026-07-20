import { useState } from 'react'
import Button from '@/components/ui/Button'
import Input from '@/components/ui/Input'

// ponytail: no validation beyond non-empty; electronAPI.setBackendUrl relaunches
// the app, so a bad URL just brings the user back here to try again.
export default function BackendUrlSetup() {
  const [value, setValue] = useState('http://localhost:9622')
  const [saving, setSaving] = useState(false)

  const save = async () => {
    const url = value.trim()
    if (!url) return
    setSaving(true)
    await window.electronAPI?.setBackendUrl(url)
  }

  return (
    <div className="flex h-screen w-screen flex-col items-center justify-center gap-4 p-6 text-center">
      <h1 className="text-lg font-semibold">Connect to LightRAG backend</h1>
      <p className="max-w-sm text-sm text-muted-foreground">
        No backend URL configured yet. Enter the address of your running
        LightRAG server — this is the URL printed as{' '}
        <code>Backend starting on http://localhost:9622</code> when you run{' '}
        <code>start_project.ps1</code>, or check{' '}
        <code>logs/backend.log</code> for the &quot;Uvicorn running on&quot;
        line.
      </p>
      <Input
        value={value}
        onChange={(e: React.ChangeEvent<HTMLInputElement>) => setValue(e.target.value)}
        placeholder="http://localhost:9622"
        className="max-w-sm"
        onKeyDown={(e: React.KeyboardEvent<HTMLInputElement>) => e.key === 'Enter' && save()}
      />
      <Button onClick={save} disabled={saving || !value.trim()}>
        {saving ? 'Connecting…' : 'Connect'}
      </Button>
    </div>
  )
}
