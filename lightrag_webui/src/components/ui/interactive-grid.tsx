import { useEffect, useRef } from 'react'

interface Point {
  x: number
  y: number
}

interface Dot extends Point {
  render: (ctx: CanvasRenderingContext2D, mouse: Point, hue: number, params: CanvasParams) => void
}

interface CanvasParams {
  dotDistance: number
  dotRadius: number
  minProximity: number
}

interface InteractiveGridProps {
  dotDistance?: number
  dotRadius?: number
  minProximity?: number
  className?: string
}

export function InteractiveGrid({
  dotDistance = 30,
  dotRadius = 2,
  minProximity = 200,
  className = '',
}: InteractiveGridProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const animationFrameRef = useRef<number | null>(null)
  const dotsRef = useRef<Dot[]>([])
  const mouseRef = useRef<Point>({ x: -1000, y: -1000 })
  const hueRef = useRef(164)
  const paramsRef = useRef<CanvasParams>({ dotDistance, dotRadius, minProximity })

  useEffect(() => {
    paramsRef.current = { dotDistance, dotRadius, minProximity }
  }, [dotDistance, dotRadius, minProximity])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return

    const minProximitySquared = () => paramsRef.current.minProximity * paramsRef.current.minProximity

    const createDots = (width: number, height: number) => {
      const dots: Dot[] = []
      const { dotDistance: distance } = paramsRef.current

      for (let x = 0; x <= width; x += distance) {
        for (let y = 0; y <= height; y += distance) {
          dots.push({
            x,
            y,
            render: (ctx, mouse, hue, params) => {
              const dx = x - mouse.x
              const dy = y - mouse.y
              const distSquared = dx * dx + dy * dy
              const maxDistance = minProximitySquared()

              if (distSquared <= maxDistance) {
                const brightness = 58 - (distSquared / maxDistance) * 38
                const color = `hsl(${hue} 84% ${brightness}%)`

                ctx.fillStyle = color
                ctx.strokeStyle = color
                ctx.lineWidth = 0.7
                ctx.beginPath()
                ctx.arc(x, y, params.dotRadius, 0, Math.PI * 2)
                ctx.fill()

                ctx.globalAlpha = 0.42
                ctx.beginPath()
                ctx.moveTo(x, y)
                ctx.lineTo(mouse.x, mouse.y)
                ctx.stroke()
                ctx.globalAlpha = 1
                return
              }

              ctx.fillStyle = 'hsl(220 16% 42% / 0.34)'
              ctx.beginPath()
              ctx.arc(x, y, params.dotRadius, 0, Math.PI * 2)
              ctx.fill()
            },
          })
        }
      }

      dotsRef.current = dots
    }

    const resizeCanvas = () => {
      const { innerWidth, innerHeight, devicePixelRatio } = window
      const ratio = Math.min(devicePixelRatio || 1, 2)
      canvas.width = innerWidth * ratio
      canvas.height = innerHeight * ratio
      canvas.style.width = `${innerWidth}px`
      canvas.style.height = `${innerHeight}px`
      const ctx = canvas.getContext('2d')
      ctx?.setTransform(ratio, 0, 0, ratio, 0, 0)
      createDots(innerWidth, innerHeight)
    }

    const handleMouseMove = (event: MouseEvent) => {
      const rect = canvas.getBoundingClientRect()
      const x = event.clientX - rect.left
      const y = event.clientY - rect.top
      mouseRef.current = { x, y }
      hueRef.current = ((x / rect.width + y / rect.height) * 360) % 360
    }

    const handleMouseLeave = () => {
      mouseRef.current = { x: -1000, y: -1000 }
    }

    const animate = () => {
      const ctx = canvas.getContext('2d')
      if (!ctx) return

      ctx.clearRect(0, 0, canvas.width, canvas.height)
      dotsRef.current.forEach((dot) => {
        dot.render(ctx, mouseRef.current, hueRef.current, paramsRef.current)
      })
      animationFrameRef.current = requestAnimationFrame(animate)
    }

    resizeCanvas()
    animate()

    window.addEventListener('mousemove', handleMouseMove)
    window.addEventListener('mouseleave', handleMouseLeave)
    window.addEventListener('resize', resizeCanvas)

    return () => {
      window.removeEventListener('mousemove', handleMouseMove)
      window.removeEventListener('mouseleave', handleMouseLeave)
      window.removeEventListener('resize', resizeCanvas)
      if (animationFrameRef.current !== null) {
        cancelAnimationFrame(animationFrameRef.current)
      }
    }
  }, [])

  return (
    <div className={`pointer-events-none absolute inset-0 overflow-hidden ${className}`}>
      <canvas
        ref={canvasRef}
        aria-hidden="true"
        className="absolute inset-0 block h-full w-full"
        style={{ background: 'transparent' }}
      />
    </div>
  )
}
