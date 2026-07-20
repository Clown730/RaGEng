'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { cn } from '@/lib/utils'

const ease = [0.22, 1, 0.36, 1] as const

const panelSize = { width: 300, height: 270, borderRadius: 18 }
const closedPanelShape = {
  borderTopLeftRadius: 18,
  borderTopRightRadius: 18,
  borderBottomRightRadius: 18,
  borderBottomLeftRadius: 360,
  x: 320,
  y: -270,
}

const openPanelShape = {
  borderTopLeftRadius: 18,
  borderTopRightRadius: 18,
  borderBottomRightRadius: 18,
  borderBottomLeftRadius: 18,
  x: 0,
  y: 0,
}

const panelStack = [
  { className: 'bg-zinc-500', openDelay: 0, closeDelay: 0.11, zIndex: 10 },
  { className: 'bg-zinc-700', openDelay: 0.055, closeDelay: 0.055, zIndex: 20 },
  { className: 'bg-[#050507]', openDelay: 0.11, closeDelay: 0, zIndex: 30 },
]

export interface LiquidMorphMenuItem {
  value: string
  label: string
  active?: boolean
  locked?: boolean
  onClick?: () => void
}

interface LiquidMorphFloatingMenuProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  items: LiquidMorphMenuItem[]
  className?: string
}

function MenuButton({
  label,
  active,
  locked,
  onClick,
  index,
  reduceMotion,
}: {
  label: string
  active?: boolean
  locked?: boolean
  onClick?: () => void
  index: number
  reduceMotion: boolean
}) {
  const [hovered, setHovered] = useState(false)
  const animatingRef = useRef(false)
  const pendingLeaveRef = useRef(false)
  const chars = label.split('')
  const lockDuration = 24 * chars.length + 220

  const handleEnter = useCallback(() => {
    if (reduceMotion) return
    pendingLeaveRef.current = false
    if (hovered) return
    setHovered(true)
    animatingRef.current = true
    window.setTimeout(() => {
      animatingRef.current = false
      if (pendingLeaveRef.current) {
        pendingLeaveRef.current = false
        setHovered(false)
      }
    }, lockDuration)
  }, [hovered, lockDuration, reduceMotion])

  const handleLeave = useCallback(() => {
    if (reduceMotion) return
    if (animatingRef.current) {
      pendingLeaveRef.current = true
    } else {
      setHovered(false)
    }
  }, [reduceMotion])

  return (
    <motion.button
      type="button"
      onClick={locked ? undefined : onClick}
      onMouseEnter={handleEnter}
      onMouseLeave={handleLeave}
      aria-current={active ? 'page' : undefined}
      aria-disabled={locked || undefined}
      title={locked ? 'Locked — ask an admin for access' : undefined}
      className={cn(
        'relative h-8 overflow-hidden rounded-md px-2 text-left text-lg font-semibold leading-none outline-none transition-colors focus-visible:ring-2 focus-visible:ring-white/70',
        locked
          ? 'cursor-not-allowed text-zinc-600 line-through decoration-2'
          : active
            ? 'text-white'
            : 'text-zinc-400 hover:text-zinc-100'
      )}
      initial={{ opacity: 0, x: 10 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{
        duration: reduceMotion ? 0 : 0.28,
        delay: reduceMotion ? 0 : 0.12 + 0.04 * index,
        ease,
      }}
    >
      {active && <span className="absolute top-1/2 left-0 h-5 w-1 -translate-y-1/2 rounded-full bg-white" />}
      <span className="flex justify-start pl-3">
        {chars.map((char, i) => (
          <span key={`${char}-${i}`} className="inline-block overflow-hidden" style={{ height: '1em' }}>
            <span
              className="flex flex-col"
              style={{
                height: '2em',
                transform: hovered ? 'translateY(-50%)' : 'translateY(0%)',
                transitionDelay: hovered ? `${24 * i}ms` : '0ms',
                transitionDuration: hovered ? '650ms' : '0ms',
                transitionProperty: 'transform',
                transitionTimingFunction: 'cubic-bezier(0.22, 1, 0.36, 1)',
              }}
            >
              <span className="block" style={{ height: '1em', lineHeight: '1em' }}>
                {char === ' ' ? '\u00a0' : char}
              </span>
              <span aria-hidden className="block" style={{ height: '1em', lineHeight: '1em' }}>
                {char === ' ' ? '\u00a0' : char}
              </span>
            </span>
          </span>
        ))}
      </span>
    </motion.button>
  )
}

export function LiquidMorphFloatingMenu({
  open,
  onOpenChange,
  items,
  className,
}: LiquidMorphFloatingMenuProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const reduceMotion = useReducedMotion() ?? false

  useEffect(() => {
    if (!open) return

    const handleMouseDown = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        onOpenChange(false)
      }
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onOpenChange(false)
    }

    document.addEventListener('mousedown', handleMouseDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('mousedown', handleMouseDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [open, onOpenChange])

  return (
    <div
      ref={containerRef}
      className={cn(
        'pointer-events-none fixed top-2 right-2 z-[100] h-[270px] w-[300px] overflow-visible [-webkit-app-region:no-drag]',
        className
      )}
    >
      <AnimatePresence>
        {open && (
          <>
            {panelStack.slice(0, 2).map((panel) => (
              <motion.div
                key={panel.className}
                aria-hidden="true"
                className={cn('absolute top-0 right-0 origin-top-right shadow-lg shadow-zinc-950/20', panel.className)}
                initial={reduceMotion ? { opacity: 0 } : { opacity: 1, ...panelSize, ...closedPanelShape }}
                animate={reduceMotion ? { opacity: 1 } : { opacity: 1, ...panelSize, ...openPanelShape }}
                exit={
                  reduceMotion
                    ? { opacity: 0 }
                    : {
                      opacity: 1,
                      ...panelSize,
                      ...closedPanelShape,
                      transition: {
                        delay: panel.closeDelay,
                        duration: 0.58,
                        ease: [0.77, 0, 0.175, 1],
                        borderBottomLeftRadius: { duration: 0.72, ease: 'linear' },
                      },
                    }
                }
                style={{ zIndex: panel.zIndex }}
                transition={{
                  delay: reduceMotion ? 0 : panel.openDelay,
                  duration: reduceMotion ? 0.12 : 0.58,
                  ease: [0.77, 0, 0.175, 1],
                  borderBottomLeftRadius: { duration: reduceMotion ? 0.12 : 0.72, ease: 'linear' },
                }}
              />
            ))}
            <motion.nav
              aria-label="Main navigation"
              className="pointer-events-auto absolute top-0 right-0 flex origin-top-right flex-col overflow-hidden border border-zinc-700/70 bg-[#050507] text-white shadow-lg shadow-zinc-950/30"
              initial={reduceMotion ? { opacity: 0 } : { opacity: 1, ...panelSize, ...closedPanelShape }}
              animate={reduceMotion ? { opacity: 1 } : { opacity: 1, ...panelSize, ...openPanelShape }}
              exit={
                reduceMotion
                  ? { opacity: 0 }
                  : {
                    opacity: 1,
                    ...panelSize,
                    ...closedPanelShape,
                    transition: {
                      delay: panelStack[2].closeDelay,
                      duration: 0.58,
                      ease: [0.77, 0, 0.175, 1],
                      borderBottomLeftRadius: { duration: 0.72, ease: 'linear' },
                    },
                  }
              }
              style={{ zIndex: panelStack[2].zIndex }}
              transition={{
                delay: reduceMotion ? 0 : panelStack[2].openDelay,
                duration: reduceMotion ? 0.12 : 0.58,
                ease: [0.77, 0, 0.175, 1],
                borderBottomLeftRadius: { duration: reduceMotion ? 0.12 : 0.72, ease: 'linear' },
              }}
            >
              <div className="relative z-10 flex h-full flex-col justify-center gap-3 px-6 py-5">
                {items.map((item, index) => (
                  <MenuButton
                    key={item.value}
                    label={item.label}
                    active={item.active}
                    locked={item.locked}
                    onClick={item.onClick}
                    index={index}
                    reduceMotion={reduceMotion}
                  />
                ))}
              </div>
            </motion.nav>
          </>
        )}
      </AnimatePresence>
    </div>
  )
}
