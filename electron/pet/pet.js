const petApi = window.electronAPI
const petImage = document.querySelector('#pet')

const State = {
  IDLE: 'idle',
  ACTION: 'action',
  PRESSING: 'pressing',
  RAISING: 'raising',
  DRAGGING: 'dragging',
  DROPPING: 'dropping',
  WALKING: 'walking',
  FALLING: 'falling',
  SLEEPING: 'sleeping'
}

let manifest = { animations: [] }
let groups = {
  defaultIdle: [],
  idleExtras: [],
  touchHead: [],
  raisedDynamic: [],
  raisedStart: [],
  raisedLoop: [],
  raisedEnd: [],
  walkLeft: [],
  walkRight: [],
  fallLeft: [],
  fallRight: [],
  actionPool: [],
  sleepStart: [],
  sleepLoop: [],
  sleepEnd: [],
  startup: []
}
let state = State.IDLE
let activeAnimation = null
let frameIndex = 0
let animationTimer = 0
let idleTimer = 0
let holdTimer = 0
let moveFrame = 0
let pointerState = null
let petLeft = 0
let petTop = 0
let lastMoveDirection = 'right'
const PET_WIDTH = 160
const PET_HEIGHT = 160
const PET_EDGE_MARGIN = 24
const IDLE_ACTION_MIN_MS = 3000
const IDLE_ACTION_RANDOM_MS = 4000
const WALK_ACTION_CHANCE = 0.25
const FALL_DROP_DURATION_MS = 360
const SLEEP_IDLE_THRESHOLD_MS = 90000
let lastInteractionAt = Date.now()

function clampLeft(left) {
  const maxLeft = Math.max(0, window.innerWidth - PET_WIDTH)
  return Math.min(Math.max(left, 0), maxLeft)
}

function clampTop(top) {
  const maxTop = Math.max(0, window.innerHeight - PET_HEIGHT)
  return Math.min(Math.max(top, 0), maxTop)
}

function setPetLeft(left) {
  petLeft = clampLeft(left)
  petImage.style.left = `${petLeft}px`
}

function setPetTop(top) {
  petTop = clampTop(top)
  petImage.style.top = `${petTop}px`
}

function pick(items) {
  if (!items.length) return null
  return items[Math.floor(Math.random() * items.length)]
}

function normalizedId(animation) {
  return animation.id.replaceAll('\\', '/').toLowerCase()
}

function scoreBySuffix(animation) {
  const id = normalizedId(animation)
  if (id.endsWith('/b')) return 0
  if (id.endsWith('/b_2')) return 1
  if (id.endsWith('/b_3')) return 2
  if (id.endsWith('/a')) return 3
  if (id.endsWith('/c')) return 4
  return 5
}

function byDurationThenName(a, b) {
  return scoreBySuffix(a) - scoreBySuffix(b) || a.id.localeCompare(b.id)
}

function preferLoopThenStart(a, b) {
  const aid = normalizedId(a)
  const bid = normalizedId(b)
  const score = (id) => {
    if (id.includes('/b_nomal')) return 0
    if (id.includes('/a_nomal')) return 1
    if (id.includes('/c_nomal')) return 2
    return 3
  }
  return score(aid) - score(bid) || a.id.localeCompare(b.id)
}

function buildAnimationGroups() {
  const animations = manifest.animations
    .filter((animation) => animation.frames.length > 0)
    .sort((a, b) => a.id.localeCompare(b.id, undefined, { numeric: true }))

  groups.defaultIdle = animations
    .filter((animation) => {
      const id = normalizedId(animation)
      return id.includes('default/nomal/')
    })
    .sort(byDurationThenName)

  groups.idleExtras = animations.filter((animation) => {
    const id = normalizedId(animation)
    return (
      id.includes('idel/yawning/nomal') ||
      id.includes('idel/boring/b_nomal') ||
      id.includes('idel/meow') ||
      id.includes('idel/bubbles')
    )
  })

  groups.touchHead = animations.filter((animation) =>
    normalizedId(animation).includes('touch_head')
  )

  groups.raisedDynamic = animations.filter((animation) =>
    normalizedId(animation).includes('raise/raised_dynamic/nomal')
  )
  groups.raisedStart = animations.filter((animation) =>
    normalizedId(animation).includes('raise/raised_static/a_nomal')
  )
  groups.raisedLoop = animations.filter((animation) =>
    normalizedId(animation).includes('raise/raised_static/b_nomal')
  )
  groups.raisedEnd = animations.filter((animation) =>
    normalizedId(animation).includes('raise/raised_static/c_nomal')
  )
  groups.walkLeft = animations
    .filter((animation) => normalizedId(animation).includes('move/walk.left'))
    .filter((animation) => normalizedId(animation).includes('_nomal'))
    .sort(preferLoopThenStart)
  groups.walkRight = animations
    .filter((animation) => normalizedId(animation).includes('move/walk.right'))
    .filter((animation) => normalizedId(animation).includes('_nomal'))
    .sort(preferLoopThenStart)
  groups.fallLeft = animations
    .filter((animation) => normalizedId(animation).includes('move/fall.left'))
    .filter((animation) => normalizedId(animation).includes('_nomal'))
    .sort(preferLoopThenStart)
  groups.fallRight = animations
    .filter((animation) => normalizedId(animation).includes('move/fall.right'))
    .filter((animation) => normalizedId(animation).includes('_nomal'))
    .sort(preferLoopThenStart)

  const byPrefix = (prefix) =>
    animations.filter((animation) => normalizedId(animation).startsWith(`${prefix}/`))
  const withNomal = (prefix) =>
    byPrefix(prefix).filter((animation) => normalizedId(animation).includes('/nomal'))

  groups.actionPool = [
    byPrefix('bday'),
    withNomal('drink'),
    withNomal('eat'),
    withNomal('gift'),
    withNomal('levelup'),
    withNomal('music'),
    withNomal('pinch'),
    byPrefix('say'),
    withNomal('sidehide_left_main'),
    withNomal('sidehide_left_rise'),
    withNomal('sidehide_right_main'),
    withNomal('sidehide_right_rise'),
    withNomal('state'),
    withNomal('switch'),
    withNomal('think'),
    byPrefix('touch_body').filter((animation) => normalizedId(animation).includes('_happy')),
    withNomal('work')
  ].flat()

  groups.sleepStart = byPrefix('sleep').filter((animation) =>
    normalizedId(animation).includes('a_nomal')
  )
  groups.sleepLoop = byPrefix('sleep').filter((animation) =>
    normalizedId(animation).includes('b_nomal')
  )
  groups.sleepEnd = byPrefix('sleep').filter((animation) =>
    normalizedId(animation).includes('c_nomal')
  )
  groups.startup = byPrefix('startup').filter(
    (animation) => normalizedId(animation) === 'startup/nomal'
  )
}

function clearTimers() {
  window.clearTimeout(animationTimer)
  window.clearTimeout(idleTimer)
  window.clearTimeout(holdTimer)
  window.cancelAnimationFrame(moveFrame)
}

function play(animation, options = {}) {
  const { loop = false, next = null, forceState = state } = options
  if (!animation || animation.frames.length === 0) {
    if (next) next()
    return false
  }
  activeAnimation = { ...animation, loop, next }
  state = forceState
  frameIndex = 0
  window.clearTimeout(animationTimer)
  renderFrame()
  return true
}

function renderFrame() {
  if (!activeAnimation || activeAnimation.frames.length === 0) return

  const frame = activeAnimation.frames[frameIndex]
  petImage.src = frame.src
  petImage.classList.add('ready')
  frameIndex += 1

  if (frameIndex >= activeAnimation.frames.length) {
    if (activeAnimation.loop) {
      frameIndex = 0
    } else {
      const next = activeAnimation.next
      activeAnimation = null
      if (next) next()
      return
    }
  }

  animationTimer = window.setTimeout(renderFrame, Math.max(70, frame.duration))
}

function scheduleIdleExtra() {
  window.clearTimeout(idleTimer)
  idleTimer = window.setTimeout(() => {
    if (state !== State.IDLE || pointerState) {
      scheduleIdleExtra()
      return
    }
    if (
      groups.sleepLoop.length &&
      Date.now() - lastInteractionAt >= SLEEP_IDLE_THRESHOLD_MS
    ) {
      startSleep()
      return
    }

    if (
      (groups.walkLeft.length || groups.walkRight.length) &&
      Math.random() < WALK_ACTION_CHANCE
    ) {
      startFloorWalk()
      return
    }

    const animation = pick(groups.idleExtras.concat(groups.actionPool))
    if (!animation) {
      scheduleIdleExtra()
      return
    }
    play(animation, {
      forceState: State.ACTION,
      next: startIdle
    })
  }, IDLE_ACTION_MIN_MS + Math.random() * IDLE_ACTION_RANDOM_MS)
}

function startSleep() {
  window.clearTimeout(idleTimer)
  const loopIt = () =>
    play(pick(groups.sleepLoop), { loop: true, forceState: State.SLEEPING })
  const start = pick(groups.sleepStart)
  if (start) {
    play(start, { forceState: State.SLEEPING, next: loopIt })
  } else {
    loopIt()
  }
}

function wakeFromSleep() {
  lastInteractionAt = Date.now()
  const end = pick(groups.sleepEnd)
  if (end) {
    play(end, { forceState: State.ACTION, next: startIdle })
  } else {
    startIdle()
  }
}

function startIdle() {
  const animation = pick(groups.defaultIdle) || pick(groups.idleExtras)
  if (!animation) return
  play(animation, {
    loop: true,
    forceState: State.IDLE
  })
  scheduleIdleExtra()
}

function playOnceFrom(pool, next = startIdle) {
  if (
    state === State.DRAGGING ||
    state === State.RAISING ||
    state === State.DROPPING ||
    state === State.WALKING ||
    state === State.FALLING
  ) {
    return
  }
  const animation = pick(pool)
  if (!animation) return
  play(animation, {
    forceState: State.ACTION,
    next
  })
}

function animatePetTo({ left, top, duration, easing = easeInOutQuad, next }) {
  const startLeft = petLeft
  const startTop = petTop
  const startTime = performance.now()
  window.cancelAnimationFrame(moveFrame)

  const tick = (now) => {
    const progress = Math.min(1, (now - startTime) / duration)
    const eased = easing(progress)
    setPetLeft(startLeft + (left - startLeft) * eased)
    setPetTop(startTop + (top - startTop) * eased)

    if (progress < 1) {
      moveFrame = window.requestAnimationFrame(tick)
    } else if (next) {
      next()
    }
  }

  moveFrame = window.requestAnimationFrame(tick)
}

function easeInOutQuad(progress) {
  return progress < 0.5
    ? 2 * progress * progress
    : 1 - Math.pow(-2 * progress + 2, 2) / 2
}

function easeInGravity(progress) {
  return progress * progress * progress
}

function startFloorWalk(direction = null) {
  if (state !== State.IDLE || pointerState) return

  const floorTop = clampTop(Number.POSITIVE_INFINITY)
  setPetTop(floorTop)

  const canLeft = petLeft > PET_EDGE_MARGIN
  const canRight = petLeft < window.innerWidth - PET_WIDTH - PET_EDGE_MARGIN
  const chosenDirection =
    direction ||
    (!canLeft ? 'right' : !canRight ? 'left' : Math.random() < 0.5 ? 'left' : 'right')
  const pool = chosenDirection === 'left' ? groups.walkLeft : groups.walkRight
  const animation = pool[0] || pick(pool)

  if (!animation) {
    scheduleIdleExtra()
    return
  }

  const distance = 80 + Math.random() * 160
  const targetLeft = clampLeft(
    petLeft + (chosenDirection === 'left' ? -distance : distance)
  )
  if (Math.abs(targetLeft - petLeft) < 8) {
    scheduleIdleExtra()
    return
  }

  lastMoveDirection = chosenDirection
  play(animation, {
    loop: true,
    forceState: State.WALKING
  })
  animatePetTo({
    left: targetLeft,
    top: floorTop,
    duration: Math.max(700, Math.abs(targetLeft - petLeft) * 13),
    next: startIdle
  })
}

function playTouchHead() {
  playOnceFrom(groups.touchHead)
}

function beginRaise() {
  if (!pointerState || state !== State.PRESSING) return
  state = State.RAISING
  petImage.classList.add('dragging')

  const dynamic = pick(groups.raisedDynamic)
  const start = pick(groups.raisedStart)
  const loop = pick(groups.raisedLoop)

  const enterLoop = () => {
    play(loop || start || dynamic || pick(groups.defaultIdle), {
      loop: true,
      forceState: State.DRAGGING
    })
  }

  if (dynamic) {
    play(dynamic, {
      forceState: State.RAISING,
      next: () => {
        if (start) {
          play(start, { forceState: State.RAISING, next: enterLoop })
        } else {
          enterLoop()
        }
      }
    })
  } else if (start) {
    play(start, { forceState: State.RAISING, next: enterLoop })
  } else {
    enterLoop()
  }
}

function finishDragOrClick() {
  const wasDragging = state === State.DRAGGING || state === State.RAISING
  const moved = pointerState?.moved
  pointerState = null
  window.clearTimeout(holdTimer)
  petImage.classList.remove('dragging')
  if (!petImage.matches(':hover')) petApi.setPetInteractive(false)

  if (wasDragging || moved) {
    dropToFloor(() => {
      const end = pick(groups.raisedEnd)
      if (end) {
        play(end, { forceState: State.DROPPING, next: startIdle })
      } else {
        startIdle()
      }
    })
    return
  }

  petApi.toggleMainWindow()
  playTouchHead()
}

function dropToFloor(next) {
  const floorTop = clampTop(Number.POSITIVE_INFINITY)
  if (petTop === floorTop) {
    next()
    return
  }
  const fallPool = lastMoveDirection === 'left' ? groups.fallLeft : groups.fallRight
  const fallAnimation = fallPool[0] || pick(fallPool)
  petImage.classList.add('falling')
  if (fallAnimation) {
    play(fallAnimation, {
      loop: true,
      forceState: State.FALLING
    })
  }
  animatePetTo({
    left: petLeft,
    top: floorTop,
    duration: FALL_DROP_DURATION_MS,
    easing: easeInGravity,
    next: () => {
      petImage.classList.remove('falling')
      next()
    }
  })
}

petImage.addEventListener('pointerenter', () => {
  if (!pointerState) petApi.setPetInteractive(true)
})

petImage.addEventListener('pointerleave', () => {
  if (!pointerState) petApi.setPetInteractive(false)
})

petImage.addEventListener('pointerdown', (event) => {
  if (event.button !== 0) return
  lastInteractionAt = Date.now()
  if (state === State.SLEEPING) {
    petImage.setPointerCapture(event.pointerId)
    window.cancelAnimationFrame(moveFrame)
    wakeFromSleep()
    return
  }
  petImage.setPointerCapture(event.pointerId)
  petApi.setPetInteractive(true)
  window.cancelAnimationFrame(moveFrame)
  pointerState = {
    x: event.screenX,
    y: event.screenY,
    moved: false
  }
  state = State.PRESSING
  window.clearTimeout(idleTimer)
  window.clearTimeout(holdTimer)
  holdTimer = window.setTimeout(beginRaise, 420)
})

petImage.addEventListener('pointermove', (event) => {
  if (!pointerState) return

  const deltaX = event.screenX - pointerState.x
  const deltaY = event.screenY - pointerState.y
  if (Math.abs(deltaX) + Math.abs(deltaY) < 1) return

  pointerState.moved = true
  pointerState.x = event.screenX
  pointerState.y = event.screenY
  if (deltaX < 0) lastMoveDirection = 'left'
  if (deltaX > 0) lastMoveDirection = 'right'

  if (state === State.PRESSING) {
    beginRaise()
  }

  if (state === State.RAISING || state === State.DRAGGING) {
    setPetLeft(petLeft + deltaX)
    setPetTop(petTop + deltaY)
  }
})

petImage.addEventListener('pointerup', finishDragOrClick)
petImage.addEventListener('pointercancel', finishDragOrClick)

async function boot() {
  setPetLeft(window.innerWidth - PET_WIDTH - PET_EDGE_MARGIN)
  setPetTop(window.innerHeight - PET_HEIGHT)
  manifest = await petApi.getPetManifest()
  buildAnimationGroups()
  const animationCount =
    groups.defaultIdle.length +
    groups.idleExtras.length +
    groups.touchHead.length +
    groups.raisedDynamic.length +
    groups.raisedStart.length +
    groups.raisedLoop.length +
    groups.raisedEnd.length
    + groups.walkLeft.length
    + groups.walkRight.length
    + groups.fallLeft.length
    + groups.fallRight.length

  if (animationCount === 0) {
    console.error(`No pet animations found at ${manifest.assetRoot || 'unknown asset root'}`)
    return
  }

  const startupAnimation = pick(groups.startup)
  if (startupAnimation) {
    play(startupAnimation, { forceState: State.ACTION, next: startIdle })
  } else {
    startIdle()
  }
}

window.addEventListener('beforeunload', clearTimers)

boot().catch((error) => {
  console.error(error)
})
