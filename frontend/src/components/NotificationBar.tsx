import { useState } from 'react'
import { useAppExperience } from '../context/AppExperienceContext'
import { BellIcon } from './Icons'

export function NotificationBar() {
  const {
    notifications,
    activeBanner,
    unreadCount,
    markAllRead,
    dismissBanner,
    clearNotifications,
    triggerSound,
  } = useAppExperience()
  const [drawerOpen, setDrawerOpen] = useState(false)

  const latest = activeBanner ?? notifications[0] ?? null

  return (
    <>
      <div className="notification-ticker" role="region" aria-label="Live notification bar">
        <div className="ticker-left">
          <span className={`ticker-dot level-${latest?.level ?? 'info'}`} />
          <span className="ticker-label">LIVE FEED</span>
          <span className="ticker-message">
            {latest ? (
              <>
                <strong>{latest.title}</strong>
                {latest.detail ? ` — ${latest.detail}` : ''}
              </>
            ) : (
              'All systems nominal. Waiting for invoice or audit events.'
            )}
          </span>
        </div>
        <div className="ticker-actions">
          {activeBanner && (
            <button type="button" className="text-button" onClick={dismissBanner}>
              Dismiss
            </button>
          )}
          <button
            type="button"
            className="notif-trigger"
            aria-expanded={drawerOpen}
            onClick={() => {
              const next = !drawerOpen
              setDrawerOpen(next)
              if (next) markAllRead()
              triggerSound('click')
            }}
          >
            <BellIcon size={15} />
            <span>Alerts</span>
            {unreadCount > 0 && <span className="notif-badge">{unreadCount}</span>}
          </button>
        </div>
      </div>

      {activeBanner && (
        <div className={`toast-banner level-${activeBanner.level}`} role="status" aria-live="polite">
          <div className="toast-copy">
            <strong>{activeBanner.title}</strong>
            {activeBanner.detail && <p>{activeBanner.detail}</p>}
          </div>
          <button type="button" className="toast-close" onClick={dismissBanner} aria-label="Close alert">
            ×
          </button>
        </div>
      )}

      {drawerOpen && (
        <aside className="notif-drawer" aria-label="Notification history">
          <div className="notif-drawer-head">
            <div>
              <p className="eyebrow">EVENT STREAM</p>
              <h3>Recent notifications</h3>
            </div>
            <div className="notif-drawer-controls">
              {notifications.length > 0 && (
                <button type="button" className="text-button" onClick={clearNotifications}>
                  Clear
                </button>
              )}
              <button
                type="button"
                className="secondary-button"
                onClick={() => {
                  setDrawerOpen(false)
                  triggerSound('click')
                }}
              >
                Close
              </button>
            </div>
          </div>
          <div className="notif-list">
            {notifications.length === 0 ? (
              <p className="notif-empty">No recent notifications.</p>
            ) : (
              notifications.map((item) => (
                <article className={`notif-item level-${item.level}`} key={item.id}>
                  <div className="notif-item-head">
                    <strong>{item.title}</strong>
                    <time>{item.timestamp}</time>
                  </div>
                  {item.detail && <p>{item.detail}</p>}
                </article>
              ))
            )}
          </div>
        </aside>
      )}
    </>
  )
}
