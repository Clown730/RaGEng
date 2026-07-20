import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { XIcon } from 'lucide-react'
import { useSettingsStore } from '@/stores/settings'
import { SiteInfo } from '@/lib/constants'
import { cn } from '@/lib/utils'
import logoUrl from '../../../resources/Logo/9e_Logo.png'

interface NavItem {
  value: string
  labelKey?: string
  label?: string
}

const NAV_ITEMS: NavItem[] = [
  { value: 'retrieval', labelKey: 'header.retrieval' },
  { value: 'knowledge-graph', labelKey: 'header.knowledgeGraph' },
  { value: 'documents', labelKey: 'header.documents' },
  { value: 'api', labelKey: 'header.api' },
  { value: 'calculate', label: 'Calculate' },
]

interface NavSidebarProps {
  open: boolean
  onOpenChange: (open: boolean) => void
}

export default function NavSidebar({ open, onOpenChange }: NavSidebarProps) {
  const { t } = useTranslation()
  const currentTab = useSettingsStore.use.currentTab()

  useEffect(() => {
    if (!open) return
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onOpenChange(false)
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [open, onOpenChange])

  const handleSelect = (value: string) => {
    useSettingsStore.getState().setCurrentTab(value as any)
    onOpenChange(false)
  }

  return (
    <>
      <div
        aria-hidden="true"
        onClick={() => onOpenChange(false)}
        className={cn(
          'nav-overlay-layer nav-overlay-layer-one fixed inset-0 z-[95]',
          open && 'nav-overlay-open'
        )}
      />
      <div
        aria-hidden="true"
        className={cn(
          'nav-overlay-layer nav-overlay-layer-two fixed inset-0 z-[96]',
          open && 'nav-overlay-open',
          open ? 'pointer-events-auto' : 'pointer-events-none'
        )}
      />

      <nav
        role="dialog"
        aria-modal="true"
        aria-label={t('header.documents', 'Navigation')}
        className={cn(
          'fixed inset-0 z-[100] overflow-hidden text-white transition-[opacity,transform,filter] duration-500 ease-out motion-reduce:transition-none',
          open
            ? 'pointer-events-auto translate-x-0 opacity-100 blur-0'
            : 'pointer-events-none translate-x-8 opacity-0 blur-sm'
        )}
      >
        <div className="pointer-events-none absolute -top-[38vmax] -left-[10vmax] h-[72vmax] w-[92vmax] rounded-full bg-zinc-900/52" />
        <div className="pointer-events-none absolute -top-[30vmax] -left-[18vmax] h-[70vmax] w-[95vmax] rounded-full bg-zinc-800/26" />

        <div className="absolute top-3 left-4 flex min-w-0 items-center gap-2">
          <img src={logoUrl} alt="" className="size-8 shrink-0 rounded-md object-contain" />
          <span className="hidden truncate text-sm font-bold tracking-wide text-white sm:inline-block">
            {SiteInfo.name}
          </span>
        </div>

        <div className="absolute top-3 right-4 flex items-center gap-2">
          <button
            type="button"
            onClick={() => onOpenChange(false)}
            aria-label={t('common.close', 'Close menu')}
            className="neo-raised flex size-10 shrink-0 items-center justify-center rounded-full !bg-white/10 text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/70"
          >
            <XIcon className="size-5" strokeWidth={1.8} aria-hidden="true" />
          </button>
        </div>

        <div className="relative z-10 flex h-full items-center justify-center px-8">
          <ul className="w-full max-w-lg space-y-2 text-center">
            {NAV_ITEMS.map(({ value, labelKey, label }, index) => {
              const active = currentTab === value
              return (
                <li
                  key={value}
                  className={cn(
                    'transition-[opacity,transform] duration-500 ease-out motion-reduce:transition-none',
                    open ? 'translate-y-0 opacity-100' : 'translate-y-4 opacity-0'
                  )}
                  style={{ transitionDelay: open ? `${120 + index * 55}ms` : '0ms' }}
                >
                  <button
                    type="button"
                    onClick={() => handleSelect(value)}
                    aria-current={active ? 'page' : undefined}
                    className={cn(
                      'relative w-full text-balance px-2 py-0 text-5xl font-black uppercase leading-tight tracking-normal transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/70 sm:text-6xl',
                      active ? 'text-white' : 'text-zinc-500 hover:text-zinc-100'
                    )}
                  >
                    {active && (
                      <span className="absolute top-1/2 left-1/2 h-1 w-[min(18rem,80%)] -translate-x-1/2 -translate-y-1/2 bg-violet-400" />
                    )}
                    {labelKey ? t(labelKey) : label}
                  </button>
                </li>
              )
            })}
          </ul>
        </div>
      </nav>
    </>
  )
}
