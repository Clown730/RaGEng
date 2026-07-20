import { useState, useCallback, useEffect } from 'react'
import Button from '@/components/ui/Button'
import Textarea from '@/components/ui/Textarea'
import { calculate } from '@/api/lightrag'
import { SendIcon, EraserIcon, SlidersHorizontalIcon, XIcon } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkMath from 'remark-math'
import remarkGfm from 'remark-gfm'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'

const calculatePanelEase = [0.77, 0, 0.175, 1] as const
const calculatePanelShape = {
  borderTopLeftRadius: 20,
  borderBottomLeftRadius: 20,
}
const closedCalculatePanelShape = {
  x: '105%',
  borderTopLeftRadius: 260,
  borderBottomLeftRadius: 260,
}
const calculatePanelStack = [
  { className: 'bg-zinc-500', openDelay: 0, closeDelay: 0.12, zIndex: 111 },
  { className: 'bg-zinc-700', openDelay: 0.055, closeDelay: 0.055, zIndex: 112 },
  { className: 'bg-background', openDelay: 0.11, closeDelay: 0, zIndex: 113 },
]

export default function CalculationView() {
  const reduceMotion = useReducedMotion() ?? false
  const [query, setQuery] = useState('')
  const [report, setReport] = useState('')
  const [error, setError] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [optionsOpen, setOptionsOpen] = useState(false)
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
    <div className="relative flex size-full flex-col gap-3 overflow-hidden p-3">
      <div className="flex h-10 shrink-0 items-center justify-between">
        <h1 className="text-base font-semibold">Calculate</h1>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => setOptionsOpen(true)}
          tooltip="Calculation options"
        >
          <SlidersHorizontalIcon />
        </Button>
      </div>

      <div className="min-h-0 flex-1 overflow-auto rounded-md border bg-muted/20 p-3">
        {error && (
          <div className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-700 dark:bg-red-950/20 dark:text-red-400">
            <strong>Cannot calculate:</strong> {error}
          </div>
        )}

        {report ? (
          <div className="prose prose-sm max-w-none dark:prose-invert">
            <ReactMarkdown
              remarkPlugins={[remarkGfm, remarkMath]}
              rehypePlugins={rehypePlugins as any}
            >
              {report}
            </ReactMarkdown>
          </div>
        ) : !error ? (
          <div className="flex h-full items-center justify-center text-center text-sm text-muted-foreground">
            Ask a structural engineering question to generate a cited calculation report.
          </div>
        ) : null}
      </div>

      <form onSubmit={handleSubmit} className="flex shrink-0 items-end gap-2">
        <Textarea
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="e.g. Design a tied column to carry a factored axial load of 2000 kN"
          disabled={isLoading}
          rows={2}
          className="max-h-24 min-h-12 flex-1 resize-none"
        />
        <Button type="submit" size="sm" disabled={isLoading || !query.trim()}>
          <SendIcon className="size-4" />
          {isLoading ? 'Calculating...' : 'Calculate'}
        </Button>
      </form>

      <AnimatePresence>
        {optionsOpen && (
          <>
            <motion.div
              aria-hidden="true"
              onClick={() => setOptionsOpen(false)}
              className="fixed top-14 right-0 bottom-0 left-0 z-[100] bg-black/35"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: reduceMotion ? 0.08 : 0.18 }}
            />
            <div className="pointer-events-none fixed right-0 bottom-3 z-[111] h-[min(280px,calc(100dvh-4.75rem))] w-[min(360px,calc(100vw-1rem))] overflow-hidden">
              {calculatePanelStack.slice(0, 2).map((panel) => (
                <motion.div
                  key={panel.className}
                  aria-hidden="true"
                  className={`absolute inset-0 origin-right shadow-2xl shadow-zinc-950/30 ${panel.className}`}
                  initial={reduceMotion ? { opacity: 0 } : { opacity: 1, ...closedCalculatePanelShape }}
                  animate={reduceMotion ? { opacity: 1 } : { opacity: 1, x: 0, ...calculatePanelShape }}
                  exit={
                    reduceMotion
                      ? { opacity: 0 }
                      : {
                        opacity: 1,
                        ...closedCalculatePanelShape,
                        transition: {
                          delay: panel.closeDelay,
                          duration: 0.58,
                          ease: calculatePanelEase,
                          borderTopLeftRadius: { duration: 0.72, ease: 'linear' },
                          borderBottomLeftRadius: { duration: 0.72, ease: 'linear' },
                        },
                      }
                  }
                  style={{ zIndex: panel.zIndex }}
                  transition={{
                    delay: reduceMotion ? 0 : panel.openDelay,
                    duration: reduceMotion ? 0.12 : 0.58,
                    ease: calculatePanelEase,
                    borderTopLeftRadius: { duration: reduceMotion ? 0.12 : 0.72, ease: 'linear' },
                    borderBottomLeftRadius: { duration: reduceMotion ? 0.12 : 0.72, ease: 'linear' },
                  }}
                />
              ))}
              <motion.aside
                aria-label="Calculation options"
                className="pointer-events-auto absolute inset-0 flex origin-right flex-col overflow-hidden border-l bg-background shadow-2xl shadow-zinc-950/40"
                initial={reduceMotion ? { opacity: 0 } : { opacity: 1, ...closedCalculatePanelShape }}
                animate={reduceMotion ? { opacity: 1 } : { opacity: 1, x: 0, ...calculatePanelShape }}
                exit={
                  reduceMotion
                    ? { opacity: 0 }
                    : {
                      opacity: 1,
                      ...closedCalculatePanelShape,
                      transition: {
                        delay: calculatePanelStack[2].closeDelay,
                        duration: 0.58,
                        ease: calculatePanelEase,
                        borderTopLeftRadius: { duration: 0.72, ease: 'linear' },
                        borderBottomLeftRadius: { duration: 0.72, ease: 'linear' },
                      },
                    }
                }
                style={{ zIndex: calculatePanelStack[2].zIndex }}
                transition={{
                  delay: reduceMotion ? 0 : calculatePanelStack[2].openDelay,
                  duration: reduceMotion ? 0.12 : 0.58,
                  ease: calculatePanelEase,
                  borderTopLeftRadius: { duration: reduceMotion ? 0.12 : 0.72, ease: 'linear' },
                  borderBottomLeftRadius: { duration: reduceMotion ? 0.12 : 0.72, ease: 'linear' },
                }}
              >
                <div className="flex h-11 shrink-0 items-center justify-between border-b px-3">
                  <h2 className="text-sm font-semibold">Calculation options</h2>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="size-8"
                    onClick={() => setOptionsOpen(false)}
                    tooltip="Close"
                  >
                    <XIcon className="size-4" />
                  </Button>
                </div>
                <div className="space-y-3 overflow-auto px-3 py-2.5 text-xs">
                  <p className="text-muted-foreground">
                    The engine retrieves ACI code context, solves equations with Python, and returns a cited report.
                  </p>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={handleClear}
                    disabled={isLoading}
                    className="h-8 w-full justify-start text-xs"
                  >
                    <EraserIcon className="size-4" />
                    Clear calculation
                  </Button>
                </div>
              </motion.aside>
            </div>
          </>
        )}
      </AnimatePresence>
    </div>
  )
}
