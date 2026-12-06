import { useEffect, useState } from 'react'
import { ShieldIcon } from './Icons'

export function BootSplash() {
  const [visible, setVisible] = useState(true)
  const [exiting, setExiting] = useState(false)

  useEffect(() => {
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    if (reduced) {
      setVisible(false)
      return
    }
    const fadeTimer = window.setTimeout(() => setExiting(true), 450)
    const hideTimer = window.setTimeout(() => setVisible(false), 820)
    return () => {
      window.clearTimeout(fadeTimer)
      window.clearTimeout(hideTimer)
    }
  }, [])

  if (!visible) return null

  return (
    <div className={`boot-splash${exiting ? ' is-exiting' : ''}`} role="status" aria-label="Initializing InvoiceShield">
      <div className="boot-splash-card">
        <div className="boot-shield-ring">
          <ShieldIcon size={34} />
        </div>
        <strong>InvoiceShield</strong>
        <span>Initializing cryptographic ledger & verification engines…</span>
        <div className="boot-progress-track">
          <div className="boot-progress-fill" />
        </div>
      </div>
    </div>
  )
}

export function RouteSkeleton({ rows = 3, showCharts = false }: { rows?: number; showCharts?: boolean }) {
  return (
    <div className="skeleton-wrap" aria-busy="true" aria-label="Loading workspace content">
      <div className="skeleton-metrics">
        <div className="skeleton-card shimmer" />
        <div className="skeleton-card shimmer" />
        <div className="skeleton-card shimmer" />
      </div>
      {showCharts && (
        <div className="skeleton-charts">
          <div className="skeleton-chart-box shimmer" />
          <div className="skeleton-chart-box shimmer" />
        </div>
      )}
      <div className="skeleton-list">
        {Array.from({ length: rows }).map((_, index) => (
          <div className="skeleton-row shimmer" key={index} />
        ))}
      </div>
    </div>
  )
}

export function PipelineLoader({
  active,
  title,
  steps,
}: {
  active: boolean
  title: string
  steps: string[]
}) {
  const [currentStep, setCurrentStep] = useState(0)

  useEffect(() => {
    if (!active) {
      setCurrentStep(0)
      return
    }
    setCurrentStep(0)
    const interval = window.setInterval(() => {
      setCurrentStep((prev) => (prev < steps.length - 1 ? prev + 1 : prev))
    }, 620)
    return () => window.clearInterval(interval)
  }, [active, steps.length])

  if (!active) return null

  return (
    <div className="pipeline-loader" role="status" aria-live="polite">
      <div className="pipeline-loader-head">
        <span className="spinner-orbit" aria-hidden="true" />
        <div>
          <strong>{title}</strong>
          <small>{steps[currentStep]}</small>
        </div>
      </div>
      <div className="pipeline-steps">
        {steps.map((label, idx) => (
          <div
            key={label}
            className={`pipeline-step${idx < currentStep ? ' done' : idx === currentStep ? ' active' : ''}`}
          >
            <span className="pipeline-step-dot" />
            <span>{label}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
