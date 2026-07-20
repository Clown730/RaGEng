import type { ComponentProps } from 'react'
import { cn } from '@/lib/utils'

type CloseButtonProps = ComponentProps<'button'>

export function CloseButton({ className, ...props }: CloseButtonProps) {
  return (
    <button
      type="button"
      className={cn(
        'group relative size-8 shrink-0 overflow-hidden border-2 border-current text-current',
        className,
      )}
      {...props}
    >
      <span className="relative z-10 flex size-full items-center justify-center text-lg duration-500 group-hover:scale-0">
        ×
      </span>
      <span className="absolute top-8 left-0 size-full rotate-45 bg-red-500 duration-500 group-hover:top-5" />
      <span className="absolute top-0 left-8 size-full rotate-45 bg-red-500 duration-500 group-hover:left-5" />
      <span className="absolute top-0 right-8 size-full rotate-45 bg-red-500 duration-500 group-hover:right-5" />
      <span className="absolute right-0 bottom-8 size-full rotate-45 bg-red-500 duration-500 group-hover:bottom-5" />
    </button>
  )
}
