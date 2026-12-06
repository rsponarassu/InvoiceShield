import { useMemo, useState } from 'react'

export type ChartInvoiceItem = {
  id: string
  status: string
  invoice_number: string | null
  supplier_name?: string | null
  currency?: string
  amount?: string | null
  extraction_confidence?: 'high' | 'low'
}

const STATUS_META: Record<string, { label: string; color: string }> = {
  VERIFIED: { label: 'Verified', color: '#2ea87f' },
  OFFERED: { label: 'Offered', color: '#3b82f6' },
  FINANCED: { label: 'Financed', color: '#10b981' },
  SUBMITTED: { label: 'Submitted', color: '#d49a35' },
  FLAGGED: { label: 'Flagged', color: '#d96351' },
  DISPUTED: { label: 'Disputed', color: '#b94848' },
  REJECTED: { label: 'Rejected', color: '#9ca3af' },
  CONFIRMED: { label: 'Confirmed', color: '#0ea5e9' },
}

export function StatusDonutChart({ invoices }: { invoices: ChartInvoiceItem[] }) {
  const [hovered, setHovered] = useState<string | null>(null)

  const segments = useMemo(() => {
    const counts = new Map<string, number>()
    for (const inv of invoices) {
      const key = (inv.status || 'SUBMITTED').toUpperCase()
      counts.set(key, (counts.get(key) ?? 0) + 1)
    }
    const total = invoices.length || 1
    let cumulative = 0
    const radius = 56
    const circumference = 2 * Math.PI * radius
    return Array.from(counts.entries()).map(([status, count]) => {
      const fraction = count / total
      const dash = fraction * circumference
      const gap = circumference - dash
      const offset = -cumulative * circumference
      cumulative += fraction
      const meta = STATUS_META[status] ?? { label: status, color: '#64748b' }
      return {
        status,
        label: meta.label,
        color: meta.color,
        count,
        percent: Math.round(fraction * 100),
        dashArray: `${dash} ${gap}`,
        dashOffset: offset,
      }
    })
  }, [invoices])

  const activeSegment = segments.find((s) => s.status === hovered) ?? null

  return (
    <div className="chart-panel">
      <div className="chart-panel-head">
        <div>
          <p className="eyebrow">PIPELINE DISTRIBUTION</p>
          <h3>Invoice lifecycle breakdown</h3>
        </div>
        <span className="count-badge">{invoices.length} total</span>
      </div>
      {invoices.length === 0 ? (
        <div className="chart-empty">Submit or seed a synthetic invoice to render status distribution.</div>
      ) : (
        <div className="donut-layout">
          <div className="donut-svg-wrap">
            <svg viewBox="0 0 148 148" className="donut-svg" role="img" aria-label="Invoice status breakdown chart">
              <circle cx="74" cy="74" r="56" fill="none" stroke="var(--surface-muted)" strokeWidth="16" />
              {segments.map((seg) => (
                <circle
                  key={seg.status}
                  cx="74"
                  cy="74"
                  r="56"
                  fill="none"
                  stroke={seg.color}
                  strokeWidth={hovered === seg.status ? 19 : 16}
                  strokeDasharray={seg.dashArray}
                  strokeDashoffset={seg.dashOffset}
                  strokeLinecap="butt"
                  transform="rotate(-90 74 74)"
                  className="donut-arc"
                  onMouseEnter={() => setHovered(seg.status)}
                  onMouseLeave={() => setHovered(null)}
                />
              ))}
            </svg>
            <div className="donut-center">
              <strong>{activeSegment ? activeSegment.count : invoices.length}</strong>
              <span>{activeSegment ? activeSegment.label : 'Invoices'}</span>
            </div>
          </div>
          <div className="donut-legend">
            {segments.map((seg) => (
              <div
                key={seg.status}
                className={`legend-row${hovered === seg.status ? ' is-active' : ''}`}
                onMouseEnter={() => setHovered(seg.status)}
                onMouseLeave={() => setHovered(null)}
              >
                <span className="legend-dot" style={{ background: seg.color }} />
                <span className="legend-label">{seg.label}</span>
                <strong className="legend-val">
                  {seg.count} <small>({seg.percent}%)</small>
                </strong>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

export function ExposureBarChart({ invoices }: { invoices: ChartInvoiceItem[] }) {
  const [hoveredId, setHoveredId] = useState<string | null>(null)

  const bars = useMemo(() => {
    const withAmount = invoices
      .map((inv) => ({
        id: inv.id,
        label: inv.invoice_number ?? inv.id.slice(0, 8),
        status: inv.status,
        currency: inv.currency || 'INR',
        amount: Number(inv.amount ?? 0),
        confidence: inv.extraction_confidence ?? 'low',
      }))
      .filter((item) => Number.isFinite(item.amount) && item.amount > 0)
      .slice(0, 6)
    const maxVal = Math.max(...withAmount.map((item) => item.amount), 1)
    return withAmount.map((item) => ({
      ...item,
      ratio: Math.max(8, Math.round((item.amount / maxVal) * 100)),
      advanceEstimate: Math.round(item.amount * 0.9),
      color: (STATUS_META[item.status] ?? { color: '#2ea87f' }).color,
    }))
  }, [invoices])

  return (
    <div className="chart-panel">
      <div className="chart-panel-head">
        <div>
          <p className="eyebrow">EXPOSURE TELEMETRY</p>
          <h3>Invoice face value vs 90% advance capacity</h3>
        </div>
        <span className="count-badge">{bars.length} priced</span>
      </div>
      {bars.length === 0 ? (
        <div className="chart-empty">No numeric invoice amounts extracted yet.</div>
      ) : (
        <div className="bar-chart-list">
          {bars.map((bar) => (
            <div
              key={bar.id}
              className={`bar-row${hoveredId === bar.id ? ' is-active' : ''}`}
              onMouseEnter={() => setHoveredId(bar.id)}
              onMouseLeave={() => setHoveredId(null)}
            >
              <div className="bar-row-meta">
                <strong>{bar.label}</strong>
                <span>
                  {bar.currency} {bar.amount.toLocaleString('en-IN')}
                </span>
              </div>
              <div className="bar-track" title={`Estimated 90% advance: ${bar.currency} ${bar.advanceEstimate.toLocaleString('en-IN')}`}>
                <div className="bar-fill" style={{ width: `${bar.ratio}%`, background: bar.color }} />
                <div
                  className="bar-fill-advance"
                  style={{ width: `${Math.round(bar.ratio * 0.9)}%` }}
                />
              </div>
            </div>
          ))}
          <div className="bar-legend-note">
            <span><i className="swatch-total" /> Extracted total</span>
            <span><i className="swatch-advance" /> Illustrative 90% advance cap</span>
          </div>
        </div>
      )}
    </div>
  )
}

export function RiskScoreGauge({
  score,
  tier,
  coverage,
  confidenceLabel,
}: {
  score: number | null
  tier: string
  coverage: number
  confidenceLabel: string
}) {
  const safeScore = Math.max(0, Math.min(100, score ?? 0))
  const radius = 50
  const halfCircumference = Math.PI * radius
  const dash = (safeScore / 100) * halfCircumference
  const strokeColor =
    tier === 'AUTO_OFFER' ? '#2ea87f' : tier === 'REVIEW' ? '#d49a35' : '#d96351'

  return (
    <div className="risk-gauge-card">
      <svg viewBox="0 0 130 82" className="risk-gauge-svg" role="img" aria-label={`Trust score ${score ?? 'N/A'} out of 100`}>
        <path
          d="M 15 68 A 50 50 0 0 1 115 68"
          fill="none"
          stroke="var(--surface-muted)"
          strokeWidth="12"
          strokeLinecap="round"
        />
        <path
          d="M 15 68 A 50 50 0 0 1 115 68"
          fill="none"
          stroke={strokeColor}
          strokeWidth="12"
          strokeLinecap="round"
          strokeDasharray={`${dash} ${halfCircumference}`}
          className="gauge-arc"
        />
        <text x="65" y="55" textAnchor="middle" className="gauge-score-text">
          {score ?? '—'}
        </text>
        <text x="65" y="71" textAnchor="middle" className="gauge-sub-text">
          / 100 TRUST
        </text>
      </svg>
      <div className="risk-gauge-meta">
        <span className={`tier-pill tier-${tier.toLowerCase()}`}>{tier.replace('_', ' ')}</span>
        <small>Coverage {Math.round(coverage * 100)}% · {confidenceLabel} confidence</small>
      </div>
    </div>
  )
}

export function RiskDimensionsChart({
  dimensions,
}: {
  dimensions: Array<{ name: string; weight: number; score: number; weighted_contribution: number }>
}) {
  if (!dimensions || dimensions.length === 0) return null
  return (
    <div className="risk-dims-chart">
      {dimensions.map((dim) => (
        <div className="risk-dim-row" key={dim.name}>
          <div className="risk-dim-head">
            <span>{dim.name.replace(/_/g, ' ')}</span>
            <strong>{dim.score}/100 ({dim.weight}% wt)</strong>
          </div>
          <div className="risk-dim-track">
            <div
              className="risk-dim-fill"
              style={{
                width: `${Math.max(4, Math.min(100, dim.score))}%`,
                background: dim.score >= 80 ? '#2ea87f' : dim.score >= 50 ? '#d49a35' : '#d96351',
              }}
            />
          </div>
        </div>
      ))}
    </div>
  )
}

export function FraudConfusionVisual({
  metrics,
}: {
  metrics: { tp: number; fp: number; fn: number; tn: number; precision: number; recall: number }
}) {
  const cells = [
    { label: 'True Positive (TP)', value: metrics.tp, tone: 'ok', hint: 'Attacks correctly flagged' },
    { label: 'False Positive (FP)', value: metrics.fp, tone: 'warn', hint: 'Clean records flagged' },
    { label: 'False Negative (FN)', value: metrics.fn, tone: 'danger', hint: 'Missed attack vectors' },
    { label: 'True Negative (TN)', value: metrics.tn, tone: 'ok', hint: 'Clean baseline passed' },
  ]
  return (
    <div className="fraud-visual-grid">
      <div className="confusion-matrix">
        {cells.map((cell) => (
          <div className={`matrix-cell tone-${cell.tone}`} key={cell.label}>
            <span>{cell.label}</span>
            <strong>{cell.value}</strong>
            <small>{cell.hint}</small>
          </div>
        ))}
      </div>
      <div className="rate-bars">
        <div className="rate-bar-item">
          <div className="rate-bar-head">
            <span>Precision</span>
            <strong>{Math.round(metrics.precision * 100)}%</strong>
          </div>
          <div className="rate-track">
            <div className="rate-fill" style={{ width: `${Math.round(metrics.precision * 100)}%` }} />
          </div>
        </div>
        <div className="rate-bar-item">
          <div className="rate-bar-head">
            <span>Recall (Detection)</span>
            <strong>{Math.round(metrics.recall * 100)}%</strong>
          </div>
          <div className="rate-track">
            <div className="rate-fill" style={{ width: `${Math.round(metrics.recall * 100)}%` }} />
          </div>
        </div>
      </div>
    </div>
  )
}

export function AuditChainGraph({
  events,
}: {
  events: Array<{ id: string; event_type: string; event_hash: string; merkle_root: string | null }>
}) {
  const recent = events.slice(-6)
  if (recent.length === 0) return null
  return (
    <div className="audit-chain-visual" aria-label="Hash chain visualizer">
      <div className="audit-chain-strip">
        {recent.map((evt, index) => (
          <div className="audit-node-wrap" key={evt.id}>
            <div className={`audit-node${evt.merkle_root ? ' anchored' : ' pending'}`}>
              <span className="audit-node-type">{evt.event_type}</span>
              <code>{evt.event_hash.slice(0, 10)}…</code>
              <small>{evt.merkle_root ? 'Merkle Anchored' : 'Pending Batch'}</small>
            </div>
            {index < recent.length - 1 && <span className="audit-connector" aria-hidden="true">→</span>}
          </div>
        ))}
      </div>
    </div>
  )
}
