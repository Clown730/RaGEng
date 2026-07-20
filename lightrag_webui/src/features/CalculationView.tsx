import { useState, useCallback, useEffect } from 'react'
import Button from '@/components/ui/Button'
import Textarea from '@/components/ui/Textarea'
import { calculate } from '@/api/lightrag'
import { SendIcon, EraserIcon } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkMath from 'remark-math'
import remarkGfm from 'remark-gfm'

export default function CalculationView() {
  const [query, setQuery] = useState('')
  const [report, setReport] = useState('')
  const [error, setError] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [katexPlugin, setKatexPlugin] = useState<any>(null)

  useEffect(() => {
    import('rehype-katex').then(m => setKatexPlugin(() => m.default))
  }, [])

  const handleSubmit = useCallback(async (e: React.FormEvent) => {
    e.preventDefault()
    if (!query.trim() || isLoading) return
    setIsLoading(true)
    setReport('')
    setError('')
    try {
      const res = await calculate(query.trim())
      if (res.error) {
        setError(res.error)
      } else {
        setReport(res.report)
      }
    } catch (err: any) {
      setError(err?.response?.data?.detail || err?.message || 'Request failed')
    } finally {
      setIsLoading(false)
    }
  }, [query, isLoading])

  const handleKeyDown = useCallback((e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSubmit(e as any)
    }
  }, [handleSubmit])

  const handleClear = useCallback(() => {
    setQuery('')
    setReport('')
    setError('')
  }, [])

  const rehypePlugins = katexPlugin ? [[katexPlugin, { throwOnError: false }]] : []

  return (
    <div className="flex size-full flex-col gap-4 p-4 max-w-4xl mx-auto">
      <div className="text-sm text-muted-foreground">
        Ask a structural engineering question. The engine retrieves ACI code context,
        solves equations with Python, and returns a cited report.
      </div>

      <form onSubmit={handleSubmit} className="flex flex-col gap-2">
        <Textarea
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="e.g. Design a tied column to carry a factored axial load of 2000 kN"
          disabled={isLoading}
          rows={3}
          className="resize-none"
        />
        <div className="flex gap-2">
          <Button type="submit" size="sm" disabled={isLoading || !query.trim()}>
            <SendIcon className="size-4" />
            {isLoading ? 'Calculating...' : 'Calculate'}
          </Button>
          <Button type="button" variant="outline" size="sm" onClick={handleClear} disabled={isLoading}>
            <EraserIcon className="size-4" />
            Clear
          </Button>
        </div>
      </form>

      {error && (
        <div className="rounded-md border border-red-300 bg-red-50 dark:bg-red-950/20 p-3 text-sm text-red-700 dark:text-red-400">
          <strong>Cannot calculate:</strong> {error}
        </div>
      )}

      {report && (
        <div className="rounded-md border bg-muted/30 p-4 prose prose-sm dark:prose-invert max-w-none">
          <ReactMarkdown
            remarkPlugins={[remarkGfm, remarkMath]}
            rehypePlugins={rehypePlugins as any}
          >
            {report}
          </ReactMarkdown>
        </div>
      )}
    </div>
  )
}
