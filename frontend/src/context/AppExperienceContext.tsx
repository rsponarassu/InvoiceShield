import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { isSoundEnabled, playSound, setSoundEnabled, type SoundEffect } from '../utils/sound'

export type ThemeMode = 'emerald-light' | 'obsidian-dark' | 'midnight-slate'
export type DashboardLayoutMode = 'grid' | 'split' | 'compact'
export type NotificationLevel = 'info' | 'success' | 'warning' | 'error'

export type AppNotification = {
  id: string
  title: string
  detail?: string
  level: NotificationLevel
  timestamp: string
  read: boolean
}

type AppExperienceValue = {
  theme: ThemeMode
  setTheme: (mode: ThemeMode) => void
  cycleTheme: () => void
  soundOn: boolean
  toggleSound: () => void
  triggerSound: (effect: SoundEffect) => void
  sidebarCollapsed: boolean
  toggleSidebar: () => void
  mobileNavOpen: boolean
  setMobileNavOpen: (open: boolean) => void
  dashboardLayout: DashboardLayoutMode
  setDashboardLayout: (layout: DashboardLayoutMode) => void
  notifications: AppNotification[]
  activeBanner: AppNotification | null
  unreadCount: number
  pushNotification: (input: { title: string; detail?: string; level?: NotificationLevel; silent?: boolean }) => void
  markAllRead: () => void
  dismissBanner: () => void
  clearNotifications: () => void
  videoModalUrl: { src: string; poster: string; title: string; subtitle: string } | null
  openVideoModal: (video: { src: string; poster: string; title: string; subtitle: string }) => void
  closeVideoModal: () => void
}

const THEME_META_COLOR: Record<ThemeMode, string> = {
  'emerald-light': '#f5f7f5',
  'obsidian-dark': '#0b1210',
  'midnight-slate': '#0c111b',
}

const STORAGE_THEME = 'invoiceshield:theme'
const STORAGE_LAYOUT = 'invoiceshield:dashboard-layout'
const STORAGE_SIDEBAR = 'invoiceshield:sidebar-collapsed'

const AppExperienceContext = createContext<AppExperienceValue | null>(null)

function readInitialTheme(): ThemeMode {
  try {
    const stored = window.localStorage.getItem(STORAGE_THEME)
    if (stored === 'emerald-light' || stored === 'obsidian-dark' || stored === 'midnight-slate') {
      return stored
    }
  } catch {
    // Ignore storage access errors.
  }
  return 'emerald-light'
}

function readInitialLayout(): DashboardLayoutMode {
  try {
    const stored = window.localStorage.getItem(STORAGE_LAYOUT)
    if (stored === 'grid' || stored === 'split' || stored === 'compact') {
      return stored
    }
  } catch {
    // Ignore storage access errors.
  }
  return 'grid'
}

function readInitialSidebar(): boolean {
  try {
    return window.localStorage.getItem(STORAGE_SIDEBAR) === 'true'
  } catch {
    return false
  }
}

export function AppExperienceProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<ThemeMode>(readInitialTheme)
  const [soundOn, setSoundOnState] = useState<boolean>(() => isSoundEnabled())
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(readInitialSidebar)
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const [dashboardLayout, setDashboardLayoutState] = useState<DashboardLayoutMode>(readInitialLayout)
  const [notifications, setNotifications] = useState<AppNotification[]>(() => [
    {
      id: 'boot-ready',
      title: 'Control room telemetry active',
      detail: 'Encrypted local storage, deterministic M2 checks, and cross-lender lien guard are online.',
      level: 'info',
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      read: false,
    },
  ])
  const [activeBanner, setActiveBanner] = useState<AppNotification | null>(null)
  const [videoModalUrl, setVideoModalUrl] = useState<{ src: string; poster: string; title: string; subtitle: string } | null>(null)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    const meta = document.querySelector('meta[name="theme-color"]')
    if (meta) {
      meta.setAttribute('content', THEME_META_COLOR[theme])
    }
    try {
      window.localStorage.setItem(STORAGE_THEME, theme)
    } catch {
      // Ignore storage error.
    }
  }, [theme])

  useEffect(() => {
    if (!activeBanner) return
    const timer = window.setTimeout(() => setActiveBanner(null), 5500)
    return () => window.clearTimeout(timer)
  }, [activeBanner])

  const triggerSound = useCallback(
    (effect: SoundEffect) => {
      if (soundOn) playSound(effect)
    },
    [soundOn],
  )

  const setTheme = useCallback(
    (mode: ThemeMode) => {
      setThemeState(mode)
      playSound('theme')
    },
    [],
  )

  const cycleTheme = useCallback(() => {
    const order: ThemeMode[] = ['emerald-light', 'obsidian-dark', 'midnight-slate']
    setThemeState((prev) => order[(order.indexOf(prev) + 1) % order.length])
    playSound('theme')
  }, [])

  const toggleSound = useCallback(() => {
    setSoundOnState((prev) => {
      const next = !prev
      setSoundEnabled(next)
      if (next) playSound('click', true)
      return next
    })
  }, [])

  const toggleSidebar = useCallback(() => {
    setSidebarCollapsed((prev) => {
      const next = !prev
      try {
        window.localStorage.setItem(STORAGE_SIDEBAR, String(next))
      } catch {
        // Ignore storage error.
      }
      return next
    })
    playSound('shift')
  }, [])

  const setDashboardLayout = useCallback((layout: DashboardLayoutMode) => {
    setDashboardLayoutState(layout)
    try {
      window.localStorage.setItem(STORAGE_LAYOUT, layout)
    } catch {
      // Ignore storage error.
    }
    playSound('shift')
  }, [])

  const pushNotification = useCallback(
    ({
      title,
      detail,
      level = 'info',
      silent = false,
    }: {
      title: string
      detail?: string
      level?: NotificationLevel
      silent?: boolean
    }) => {
      const entry: AppNotification = {
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        title,
        detail,
        level,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
        read: false,
      }
      setNotifications((prev) => [entry, ...prev].slice(0, 18))
      setActiveBanner(entry)
      if (!silent) {
        if (level === 'error' || level === 'warning') {
          playSound('alert')
        } else if (level === 'success') {
          playSound('success')
        } else {
          playSound('notify')
        }
      }
    },
    [],
  )

  const markAllRead = useCallback(() => {
    setNotifications((prev) => prev.map((item) => ({ ...item, read: true })))
  }, [])

  const dismissBanner = useCallback(() => {
    setActiveBanner(null)
  }, [])

  const clearNotifications = useCallback(() => {
    setNotifications([])
    setActiveBanner(null)
    playSound('click')
  }, [])

  const openVideoModal = useCallback((video: { src: string; poster: string; title: string; subtitle: string }) => {
    setVideoModalUrl(video)
    playSound('click')
  }, [])

  const closeVideoModal = useCallback(() => {
    setVideoModalUrl(null)
    playSound('click')
  }, [])

  const unreadCount = useMemo(() => notifications.filter((item) => !item.read).length, [notifications])

  const value = useMemo<AppExperienceValue>(
    () => ({
      theme,
      setTheme,
      cycleTheme,
      soundOn,
      toggleSound,
      triggerSound,
      sidebarCollapsed,
      toggleSidebar,
      mobileNavOpen,
      setMobileNavOpen,
      dashboardLayout,
      setDashboardLayout,
      notifications,
      activeBanner,
      unreadCount,
      pushNotification,
      markAllRead,
      dismissBanner,
      clearNotifications,
      videoModalUrl,
      openVideoModal,
      closeVideoModal,
    }),
    [
      theme,
      setTheme,
      cycleTheme,
      soundOn,
      toggleSound,
      triggerSound,
      sidebarCollapsed,
      toggleSidebar,
      mobileNavOpen,
      dashboardLayout,
      setDashboardLayout,
      notifications,
      activeBanner,
      unreadCount,
      pushNotification,
      markAllRead,
      dismissBanner,
      clearNotifications,
      videoModalUrl,
      openVideoModal,
      closeVideoModal,
    ],
  )

  return <AppExperienceContext.Provider value={value}>{children}</AppExperienceContext.Provider>
}

export function useAppExperience(): AppExperienceValue {
  const ctx = useContext(AppExperienceContext)
  if (!ctx) {
    throw new Error('useAppExperience must be used inside AppExperienceProvider')
  }
  return ctx
}
