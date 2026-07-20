import { useEffect, useState, useCallback, useMemo, useRef } from 'react'
// import { MiniMap } from '@react-sigma/minimap'
import { SigmaContainer, useRegisterEvents, useSigma } from '@react-sigma/core'
import { Settings as SigmaSettings } from 'sigma/settings'
import { GraphSearchOption, OptionItem } from '@react-sigma/graph-search'
import { EdgeArrowProgram, NodePointProgram, NodeCircleProgram } from 'sigma/rendering'
import { NodeBorderProgram } from '@sigma/node-border'
import { EdgeCurvedArrowProgram, createEdgeCurveProgram } from '@sigma/edge-curve'

import FocusOnNode from '@/components/graph/FocusOnNode'
import LayoutsControl from '@/components/graph/LayoutsControl'
import GraphControl from '@/components/graph/GraphControl'
// import ThemeToggle from '@/components/ThemeToggle'
import ZoomControl from '@/components/graph/ZoomControl'
import FullScreenControl from '@/components/graph/FullScreenControl'
import Settings from '@/components/graph/Settings'
import GraphSearch from '@/components/graph/GraphSearch'
import GraphLabels from '@/components/graph/GraphLabels'
import PropertiesView from '@/components/graph/PropertiesView'
import SettingsDisplay from '@/components/graph/SettingsDisplay'
import Legend from '@/components/graph/Legend'
import LegendButton from '@/components/graph/LegendButton'
import Button from '@/components/ui/Button'

import { useSettingsStore } from '@/stores/settings'
import { useGraphStore } from '@/stores/graph'
import { labelColorDarkTheme, labelColorLightTheme } from '@/lib/constants'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { SlidersHorizontalIcon, XIcon } from 'lucide-react'

import '@react-sigma/core/lib/style.css'
import '@react-sigma/graph-search/lib/style.css'

const graphPanelEase = [0.77, 0, 0.175, 1] as const
const graphPanelShape = {
  borderTopLeftRadius: 20,
  borderBottomLeftRadius: 20,
}
const closedGraphPanelShape = {
  x: '105%',
  borderTopLeftRadius: 260,
  borderBottomLeftRadius: 260,
}
const graphPanelStack = [
  { className: 'bg-zinc-500', openDelay: 0, closeDelay: 0.12, zIndex: 111 },
  { className: 'bg-zinc-700', openDelay: 0.055, closeDelay: 0.055, zIndex: 112 },
  { className: 'bg-background', openDelay: 0.11, closeDelay: 0, zIndex: 113 },
]

// Function to create sigma settings based on theme
const createSigmaSettings = (isDarkTheme: boolean): Partial<SigmaSettings> => ({
  allowInvalidContainer: true,
  defaultNodeType: 'default',
  defaultEdgeType: 'curvedNoArrow',
  renderEdgeLabels: false,
  edgeProgramClasses: {
    arrow: EdgeArrowProgram,
    curvedArrow: EdgeCurvedArrowProgram,
    curvedNoArrow: createEdgeCurveProgram()
  },
  nodeProgramClasses: {
    default: NodeBorderProgram,
    circel: NodeCircleProgram,
    point: NodePointProgram
  },
  labelGridCellSize: 60,
  labelRenderedSizeThreshold: 12,
  enableEdgeEvents: true,
  labelColor: {
    color: isDarkTheme ? labelColorDarkTheme : labelColorLightTheme,
    attribute: 'labelColor'
  },
  edgeLabelColor: {
    color: isDarkTheme ? labelColorDarkTheme : labelColorLightTheme,
    attribute: 'labelColor'
  },
  edgeLabelSize: 8,
  labelSize: 12
  // minEdgeThickness: 2
  // labelFont: 'Lato, sans-serif'
})

const GraphEvents = () => {
  const registerEvents = useRegisterEvents()
  const sigma = useSigma()
  const [draggedNode, setDraggedNode] = useState<string | null>(null)

  useEffect(() => {
    // Register the events
    registerEvents({
      downNode: (e) => {
        setDraggedNode(e.node)
        sigma.getGraph().setNodeAttribute(e.node, 'highlighted', true)
      },
      // On mouse move, if the drag mode is enabled, we change the position of the draggedNode
      mousemovebody: (e) => {
        if (!draggedNode) return
        // Get new position of node
        const pos = sigma.viewportToGraph(e)
        sigma.getGraph().setNodeAttribute(draggedNode, 'x', pos.x)
        sigma.getGraph().setNodeAttribute(draggedNode, 'y', pos.y)

        // Prevent sigma to move camera:
        e.preventSigmaDefault()
        e.original.preventDefault()
        e.original.stopPropagation()
      },
      // On mouse up, we reset the autoscale and the dragging mode
      mouseup: () => {
        if (draggedNode) {
          setDraggedNode(null)
          sigma.getGraph().removeNodeAttribute(draggedNode, 'highlighted')
        }
      },
      // Disable the autoscale at the first down interaction
      mousedown: (e) => {
        // Only set custom BBox if it's a drag operation (mouse button is pressed)
        const mouseEvent = e.original as MouseEvent;
        if (mouseEvent.buttons !== 0 && !sigma.getCustomBBox()) {
          sigma.setCustomBBox(sigma.getBBox())
        }
      }
    })
  }, [registerEvents, sigma, draggedNode])

  return null
}

const GraphViewer = () => {
  const reduceMotion = useReducedMotion() ?? false
  const sigmaRef = useRef<any>(null)
  const prevTheme = useRef<string>('')

  const selectedNode = useGraphStore.use.selectedNode()
  const focusedNode = useGraphStore.use.focusedNode()
  const moveToSelectedNode = useGraphStore.use.moveToSelectedNode()
  const isFetching = useGraphStore.use.isFetching()

  const showPropertyPanel = useSettingsStore.use.showPropertyPanel()
  const showNodeSearchBar = useSettingsStore.use.showNodeSearchBar()
  const enableNodeDrag = useSettingsStore.use.enableNodeDrag()
  const showLegend = useSettingsStore.use.showLegend()
  const theme = useSettingsStore.use.theme()

  const [isThemeSwitching, setIsThemeSwitching] = useState(false)
  const [graphPanelOpen, setGraphPanelOpen] = useState(false)

  // Memoize sigma settings to prevent unnecessary re-creation
  const memoizedSigmaSettings = useMemo(() => {
    const isDarkTheme = theme === 'dark'
    return createSigmaSettings(isDarkTheme)
  }, [theme])

  // Detect theme changes and briefly show a loading overlay to avoid flash of
  // unstyled content. setState is inside setTimeout (async), not synchronously
  // in the effect body, so react-hooks/set-state-in-effect is not triggered.
  useEffect(() => {
    const isThemeChange = prevTheme.current && prevTheme.current !== theme
    if (isThemeChange) {
      console.log('Theme switching detected:', prevTheme.current, '->', theme)
      prevTheme.current = theme

      const switchTimer = setTimeout(() => setIsThemeSwitching(true), 0)
      const timer = setTimeout(() => {
        setIsThemeSwitching(false)
        console.log('Theme switching completed')
      }, 150)

      return () => {
        clearTimeout(switchTimer)
        clearTimeout(timer)
      }
    }
    prevTheme.current = theme
    console.log('Initialized sigma settings for theme:', theme)
  }, [theme])

  // Clean up sigma instance when component unmounts
  useEffect(() => {
    return () => {
      // TAB is mount twice in vite dev mode, this is a workaround

      const sigma = useGraphStore.getState().sigmaInstance;
      if (sigma) {
        try {
          // Destroy sigma，and clear WebGL context
          sigma.kill();
          useGraphStore.getState().setSigmaInstance(null);
          console.log('Cleared sigma instance on Graphviewer unmount');
        } catch (error) {
          console.error('Error cleaning up sigma instance:', error);
        }
      }
    };
  }, []);

  // Note: There was a useLayoutEffect hook here to set up the sigma instance and graph data,
  // but testing showed it wasn't executing or having any effect, while the backup mechanism
  // in GraphControl was sufficient. This code was removed to simplify implementation

  const onSearchFocus = useCallback((value: GraphSearchOption | null) => {
    if (value === null) useGraphStore.getState().setFocusedNode(null)
    else if (value.type === 'nodes') useGraphStore.getState().setFocusedNode(value.id)
  }, [])

  const onSearchSelect = useCallback((value: GraphSearchOption | null) => {
    if (value === null) {
      useGraphStore.getState().setSelectedNode(null)
    } else if (value.type === 'nodes') {
      useGraphStore.getState().setSelectedNode(value.id, true)
    }
  }, [])

  const autoFocusedNode = useMemo(() => focusedNode ?? selectedNode, [focusedNode, selectedNode])
  const searchInitSelectedNode = useMemo(
    (): OptionItem | null => (selectedNode ? { type: 'nodes', id: selectedNode } : null),
    [selectedNode]
  )

  // Always render SigmaContainer but control its visibility with CSS
  return (
    <div className="relative h-full w-full overflow-hidden">
      <SigmaContainer
        settings={memoizedSigmaSettings}
        className="!bg-background !size-full overflow-hidden"
        ref={sigmaRef}
      >
        <GraphControl />

        {enableNodeDrag && <GraphEvents />}

        <FocusOnNode node={autoFocusedNode} move={moveToSelectedNode} />

        <div className="absolute top-2 left-2 z-10">
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="neo-raised !border-0"
            onClick={() => setGraphPanelOpen(true)}
            tooltip="Graph controls"
          >
            <SlidersHorizontalIcon />
          </Button>
        </div>

        {showPropertyPanel && (
          <div className="absolute top-2 right-2 z-10 max-w-[calc(100%-1rem)]">
            <PropertiesView />
          </div>
        )}

        {showLegend && (
          <div className="absolute bottom-10 right-2 z-0">
            <Legend className="neo-raised !border-0 !shadow-none" />
          </div>
        )}

        {/* <div className="absolute bottom-2 right-2 flex flex-col rounded-xl border-2">
          <MiniMap width="100px" height="100px" />
        </div> */}

        <SettingsDisplay />

        <AnimatePresence>
          {graphPanelOpen && (
            <>
              <motion.div
                aria-hidden="true"
                onClick={() => setGraphPanelOpen(false)}
                className="fixed top-14 right-0 bottom-0 left-0 z-[100] bg-black/35"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={{ duration: reduceMotion ? 0.08 : 0.18 }}
              />
              <div className="pointer-events-none fixed right-0 bottom-3 z-[111] h-[min(500px,calc(100dvh-4.75rem))] w-[min(360px,calc(100vw-1rem))] overflow-hidden">
                {graphPanelStack.slice(0, 2).map((panel) => (
                  <motion.div
                    key={panel.className}
                    aria-hidden="true"
                    className={`absolute inset-0 origin-right shadow-2xl shadow-zinc-950/30 ${panel.className}`}
                    initial={reduceMotion ? { opacity: 0 } : { opacity: 1, ...closedGraphPanelShape }}
                    animate={reduceMotion ? { opacity: 1 } : { opacity: 1, x: 0, ...graphPanelShape }}
                    exit={
                      reduceMotion
                        ? { opacity: 0 }
                        : {
                          opacity: 1,
                          ...closedGraphPanelShape,
                          transition: {
                            delay: panel.closeDelay,
                            duration: 0.58,
                            ease: graphPanelEase,
                            borderTopLeftRadius: { duration: 0.72, ease: 'linear' },
                            borderBottomLeftRadius: { duration: 0.72, ease: 'linear' },
                          },
                        }
                    }
                    style={{ zIndex: panel.zIndex }}
                    transition={{
                      delay: reduceMotion ? 0 : panel.openDelay,
                      duration: reduceMotion ? 0.12 : 0.58,
                      ease: graphPanelEase,
                      borderTopLeftRadius: { duration: reduceMotion ? 0.12 : 0.72, ease: 'linear' },
                      borderBottomLeftRadius: { duration: reduceMotion ? 0.12 : 0.72, ease: 'linear' },
                    }}
                  />
                ))}
                <motion.aside
                  aria-label="Graph controls"
                  className="pointer-events-auto absolute inset-0 flex origin-right flex-col overflow-hidden border-l bg-background shadow-2xl shadow-zinc-950/40"
                  initial={reduceMotion ? { opacity: 0 } : { opacity: 1, ...closedGraphPanelShape }}
                  animate={reduceMotion ? { opacity: 1 } : { opacity: 1, x: 0, ...graphPanelShape }}
                  exit={
                    reduceMotion
                      ? { opacity: 0 }
                      : {
                        opacity: 1,
                        ...closedGraphPanelShape,
                        transition: {
                          delay: graphPanelStack[2].closeDelay,
                          duration: 0.58,
                          ease: graphPanelEase,
                          borderTopLeftRadius: { duration: 0.72, ease: 'linear' },
                          borderBottomLeftRadius: { duration: 0.72, ease: 'linear' },
                        },
                      }
                  }
                  style={{ zIndex: graphPanelStack[2].zIndex }}
                  transition={{
                    delay: reduceMotion ? 0 : graphPanelStack[2].openDelay,
                    duration: reduceMotion ? 0.12 : 0.58,
                    ease: graphPanelEase,
                    borderTopLeftRadius: { duration: reduceMotion ? 0.12 : 0.72, ease: 'linear' },
                    borderBottomLeftRadius: { duration: reduceMotion ? 0.12 : 0.72, ease: 'linear' },
                  }}
                >
                  <div className="flex h-11 shrink-0 items-center justify-between border-b px-3">
                    <h2 className="text-sm font-semibold">Graph controls</h2>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="size-8"
                      onClick={() => setGraphPanelOpen(false)}
                      tooltip="Close"
                    >
                      <XIcon className="size-4" />
                    </Button>
                  </div>
                  <div className="min-h-0 flex-1 space-y-3 overflow-auto px-3 py-2.5 text-xs">
                    <section className="space-y-2">
                      <h3 className="text-xs font-semibold">Find</h3>
                      <div className="neo-inset space-y-2 rounded-md p-2">
                        <GraphLabels />
                        {showNodeSearchBar && !isThemeSwitching && (
                          <GraphSearch
                            value={searchInitSelectedNode}
                            onFocus={onSearchFocus}
                            onChange={onSearchSelect}
                          />
                        )}
                      </div>
                    </section>

                    <section className="space-y-2">
                      <h3 className="text-xs font-semibold">View</h3>
                      <div className="neo-inset flex flex-wrap gap-1.5 rounded-md p-2 [&_button]:size-8">
                        <LayoutsControl />
                        <ZoomControl />
                        <FullScreenControl />
                        <LegendButton />
                        <Settings />
                      </div>
                    </section>
                  </div>
                </motion.aside>
              </div>
            </>
          )}
        </AnimatePresence>
      </SigmaContainer>

      {/* Loading overlay - shown when data is loading or theme is switching */}
      {(isFetching || isThemeSwitching) && (
        <div className="absolute inset-0 flex items-center justify-center bg-background/80 z-10">
          <div className="text-center">
            <div className="mb-2 h-8 w-8 animate-spin rounded-full border-4 border-primary border-t-transparent mx-auto"></div>
            <p>{isThemeSwitching ? 'Switching Theme...' : 'Loading Graph Data...'}</p>
          </div>
        </div>
      )}
    </div>
  )
}

export default GraphViewer
