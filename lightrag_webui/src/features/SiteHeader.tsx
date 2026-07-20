import { useState } from 'react'
import { SiteInfo, webuiPrefix } from '@/lib/constants'
import { useTranslation } from 'react-i18next'
import { MenuToggle } from '@/components/ui/menu-toggle'
import { CloseButton } from '@/components/ui/close-button'
import { LiquidMorphFloatingMenu, type LiquidMorphMenuItem } from '@/components/ui/liquid-morph-floating-menu'
import { useSettingsStore } from '@/stores/settings'
import { useAuthStore } from '@/stores/state'
import Button from '@/components/ui/Button'
import { navigationService } from '@/services/navigation'
import { LogOutIcon } from 'lucide-react'
import logoUrl from '../../../resources/Logo/9e_Logo.png'
import { isElectronRuntime } from '@/lib/runtimeConfig'
import { cn } from '@/lib/utils'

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

export default function SiteHeader() {
  const { t } = useTranslation()
  const currentTab = useSettingsStore.use.currentTab()
  const role = useAuthStore.use.role()
  const [navOpen, setNavOpen] = useState(false)
  const electronRuntime = isElectronRuntime()

  // Only 'admin' gets the full menu; every other role is locked to retrieval.
  const menuLocked = role !== 'admin'

  const navItems: LiquidMorphMenuItem[] = NAV_ITEMS.map(({ value, labelKey, label }) => {
    const locked = menuLocked && value !== 'retrieval'
    return {
      value,
      label: labelKey ? t(labelKey) : label!,
      active: currentTab === value,
      locked,
      onClick: locked
        ? undefined
        : () => {
            useSettingsStore.getState().setCurrentTab(value as any)
            setNavOpen(false)
          },
    }
  })

  return (
    <>
      <header
        className={cn(
          'pointer-events-none inset-x-0 top-0 z-[120] flex h-14 w-full items-center justify-between bg-transparent px-4 [-webkit-app-region:drag]',
          electronRuntime ? 'absolute rounded-t-[22px]' : 'fixed'
        )}
      >
        <div className="pointer-events-auto flex min-w-0 shrink-0 items-center gap-1.5 [-webkit-app-region:no-drag]">
          <a
            href={webuiPrefix}
            className="flex min-w-0 shrink-0 items-center gap-2 rounded-md"
          >
            <img src={logoUrl} alt="" className="size-8 shrink-0 rounded-md object-contain" />
            <span className="hidden truncate text-sm font-bold tracking-wide sm:inline-block">
              {SiteInfo.name}
            </span>
          </a>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="size-8 rounded-full"
            onClick={() => {
              setNavOpen(false)
              void navigationService.navigateToLogin()
            }}
            tooltip={t('login.logout', 'Log out')}
            aria-label={t('login.logout', 'Log out')}
          >
            <LogOutIcon className="size-4" />
          </Button>
        </div>

        <div
          className="pointer-events-auto flex shrink-0 items-center gap-2 text-foreground [-webkit-app-region:no-drag]"
          onMouseDown={(event) => event.stopPropagation()}
        >
          <div className="flex size-10 shrink-0 items-center justify-center rounded-full">
            <MenuToggle
              aria-label={t('header.documents', 'Open menu')}
              strokeWidth={3}
              open={navOpen}
              onOpenChange={setNavOpen}
              className="size-7"
            />
          </div>
          {electronRuntime && (
            <CloseButton
              aria-label={t('header.hideToTray', 'Close to tray')}
              title={t('header.hideToTray', 'Close to tray')}
              onClick={() => {
                setNavOpen(false)
                void window.electronAPI?.toggleMainWindow?.()
              }}
            />
          )}
        </div>
      </header>
      <LiquidMorphFloatingMenu open={navOpen} onOpenChange={setNavOpen} items={navItems} />
    </>
  )
}
