import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import LenderQueue from './features/lenders/LenderQueue'
import BuyerConfirmation from './features/buyers/BuyerConfirmation'
import SupplierInvoices from './features/suppliers/SupplierInvoices'
import Auditor from './features/auditor/Auditor'
import FraudLab from './features/fraudlab/FraudLab'
import { useAppExperience, type ThemeMode } from './context/AppExperienceContext'
import {
  BankIcon,
  ChainIcon,
  DocumentIcon,
  MenuIcon,
  OverviewIcon,
  PanelCollapseIcon,
  PlayIcon,
  RadarIcon,
  ShieldIcon,
  ThemeIcon,
  VolumeIcon,
} from './components/Icons'
import { BootSplash, RouteSkeleton } from './components/Loaders'
import { ExposureBarChart, StatusDonutChart } from './components/Charts'
import { VideoPlayerCard, VideoTheaterModal } from './components/MediaShowcase'
import { NotificationBar } from './components/NotificationBar'

type InvoiceSummary = {
  id: string
  status: string
  invoice_number: string | null
  invoice_date?: string | null
  supplier_name: string | null
  currency?: string
  amount?: string | null
  extraction_confidence: 'high' | 'low'
}

const areas = [
  { label: 'Overview', path: '/', code: '00', icon: OverviewIcon },
  { label: 'Supplier intake', path: '/suppliers', code: '01', icon: DocumentIcon },
  { label: 'Lender queue', path: '/lenders', code: '02', icon: BankIcon },
  { label: 'Audit trail', path: '/audit', code: '03', icon: ChainIcon },
  { label: 'Fraud lab', path: '/fraudlab', code: '04', icon: RadarIcon },
]

const THEME_LABELS: Record<ThemeMode, string> = {
  'emerald-light': 'Emerald Light',
  'obsidian-dark': 'Obsidian Dark',
  'midnight-slate': 'Midnight Slate',
}

function HealthStatus() {
  const health = useQuery({
    queryKey: ['api-health'],
    queryFn: async () => {
      const response = await fetch('/api/health')
      if (!response.ok) throw new Error('API unavailable')
      return (await response.json()) as { status: string; app: string }
    },
  })

  if (health.isPending) return <span className="health-pill pending">Checking local API</span>
  if (health.isError) return <span className="health-pill offline">API not reachable</span>
  return (
    <span className="health-pill online">
      <i /> Local API online
    </span>
  )
}

function formatTotalExposure(records: InvoiceSummary[]): string {
  const total = records.reduce((acc, item) => {
    const val = Number(item.amount ?? 0)
    return Number.isFinite(val) ? acc + val : acc
  }, 0)
  return total > 0 ? `INR ${total.toLocaleString('en-IN', { maximumFractionDigits: 0 })}` : 'INR 0'
}

function Overview() {
  const queryClient = useQueryClient()
  const { dashboardLayout, setDashboardLayout, pushNotification, triggerSound, openVideoModal } = useAppExperience()

  const invoices = useQuery({
    queryKey: ['invoices'],
    queryFn: async () => {
      const response = await fetch('/api/invoices')
      if (!response.ok) throw new Error('Could not load invoice records.')
      return response.json() as Promise<InvoiceSummary[]>
    },
  })

  const seedMutation = useMutation({
    mutationFn: async () => {
      const response = await fetch('/api/demo/seed', { method: 'POST' })
      const body = (await response.json().catch(() => null)) as { detail?: string; message?: string; invoice_number?: string } | null
      if (!response.ok) throw new Error(body?.detail ?? 'Could not seed synthetic demo invoice.')
      return body
    },
    onSuccess: async (data) => {
      await queryClient.invalidateQueries({ queryKey: ['invoices'] })
      await queryClient.invalidateQueries({ queryKey: ['lender-queue'] })
      await queryClient.invalidateQueries({ queryKey: ['audit-events'] })
      pushNotification({
        title: `Synthetic demo ready (${data?.invoice_number ?? 'INV-SYN'})`,
        detail: data?.message ?? 'Offer-ready record added to supplier & lender workspaces.',
        level: 'success',
      })
    },
    onError: (err) => {
      pushNotification({
        title: 'Demo seed failed',
        detail: err instanceof Error ? err.message : 'Unable to seed synthetic data.',
        level: 'error',
      })
    },
  })

  const resetMutation = useMutation({
    mutationFn: async () => {
      const response = await fetch('/api/demo/reset', { method: 'POST' })
      const body = (await response.json().catch(() => null)) as { detail?: string; message?: string } | null
      if (!response.ok) throw new Error(body?.detail ?? 'Could not reset demo seed.')
      return body
    },
    onSuccess: async (data) => {
      await queryClient.invalidateQueries({ queryKey: ['invoices'] })
      await queryClient.invalidateQueries({ queryKey: ['lender-queue'] })
      await queryClient.invalidateQueries({ queryKey: ['audit-events'] })
      pushNotification({
        title: 'Demo seed cleared',
        detail: data?.message ?? 'Seeded synthetic record removed while preserving other records.',
        level: 'info',
      })
    },
    onError: (err) => {
      pushNotification({
        title: 'Demo reset failed',
        detail: err instanceof Error ? err.message : 'Unable to reset demo seed.',
        level: 'error',
      })
    },
  })

  const records = invoices.data ?? []
  const offerReadyCount = records.filter((r) => r.status === 'VERIFIED' || r.status === 'OFFERED' || r.status === 'FINANCED').length

  return (
    <main className="main-content">
      <div className="page-heading">
        <div>
          <p className="eyebrow">CONTROL ROOM / LOCAL SYNTHETIC LEDGER</p>
          <h1>Invoice intake, with evidence kept in view.</h1>
          <p className="intro">
            Verify synthetic invoices, collect signed buyer decisions, inspect transparent risk telemetry, and prevent duplicate lien claims locally.
          </p>
        </div>
        <div className="heading-tools">
          <HealthStatus />
          <div className="layout-switcher" role="group" aria-label="Dashboard layout mode">
            {(['grid', 'split', 'compact'] as const).map((mode) => (
              <button
                key={mode}
                type="button"
                className={`layout-chip${dashboardLayout === mode ? ' is-active' : ''}`}
                onClick={() => setDashboardLayout(mode)}
              >
                {mode}
              </button>
            ))}
          </div>
        </div>
      </div>

      <section className="hero-banner" aria-label="Control room visual overview">
        <div className="hero-banner-copy">
          <span className="hero-pill">CRYPTOGRAPHICALLY VERIFIABLE · OFFLINE-FIRST</span>
          <h2>Deterministic 3-way match, atomic lien guard & Merkle audit trail.</h2>
          <p>
            Every uploaded PDF is wrapped with AES-256-GCM at rest, fingerprinted with HMAC-SHA256 + MinHash, and audited via hash-chained local anchors.
          </p>
          <div className="hero-actions">
            <Link className="primary-button" to="/suppliers" onClick={() => triggerSound('click')}>
              Submit invoice PDF
            </Link>
            <button
              type="button"
              className="secondary-button"
              disabled={seedMutation.isPending}
              onClick={() => seedMutation.mutate()}
            >
              {seedMutation.isPending ? 'Seeding demo…' : 'Load synthetic demo'}
            </button>
            <button
              type="button"
              className="secondary-button"
              disabled={resetMutation.isPending}
              onClick={() => resetMutation.mutate()}
            >
              {resetMutation.isPending ? 'Resetting…' : 'Reset seed'}
            </button>
            <button
              type="button"
              className="secondary-button video-cta-btn"
              onClick={() =>
                openVideoModal({
                  src: '/media/pipeline-walkthrough.mp4',
                  poster: '/media/pipeline-poster.png',
                  title: 'InvoiceShield 4-Stage Control Pipeline',
                  subtitle: 'Automated walkthrough: AES-256-GCM intake → 3-way check → signed buyer link → atomic lien & Merkle anchor.',
                })
              }
            >
              <PlayIcon size={13} /> Watch walkthrough
            </button>
          </div>
        </div>
        <div className="hero-banner-media">
          <img src="/media/hero-shield.jpg" alt="InvoiceShield cryptographic shield protecting layered invoice documents" loading="eager" />
        </div>
      </section>

      <div className={`dashboard-canvas layout-${dashboardLayout}`}>
        <section className="metrics metrics-4" aria-label="Platform status">
          <article className="metric-card">
            <span className="metric-label">Submitted invoices</span>
            <strong>{invoices.isPending ? '…' : records.length}</strong>
            <span className="metric-foot">Local SQLite records</span>
          </article>
          <article className="metric-card">
            <span className="metric-label">Cleared / Financed</span>
            <strong>{invoices.isPending ? '…' : offerReadyCount}</strong>
            <span className="metric-foot">Passed all 5 checks</span>
          </article>
          <article className="metric-card">
            <span className="metric-label">Pipeline exposure</span>
            <strong className="metric-word">{invoices.isPending ? '…' : formatTotalExposure(records)}</strong>
            <span className="metric-foot">Extracted face value</span>
          </article>
          <article className="metric-card">
            <span className="metric-label">Extraction pipeline</span>
            <strong className="metric-word">Text-layer + OCR</strong>
            <span className="metric-foot">PyMuPDF / Tesseract fallback</span>
          </article>
        </section>

        {invoices.isPending ? (
          <RouteSkeleton rows={3} showCharts />
        ) : (
          <>
            <section className="charts-grid" aria-label="Analytics graphs">
              <article className="workspace-card chart-card">
                <StatusDonutChart invoices={records} />
              </article>
              <article className="workspace-card chart-card">
                <ExposureBarChart invoices={records} />
              </article>
            </section>

            <section className="overview-lower-grid">
              <section className="workspace-card">
                <div className="section-title">
                  <div>
                    <p className="eyebrow">SUPPLIER WORKSPACE</p>
                    <h2>Recent synthetic submissions</h2>
                  </div>
                  <Link className="primary-button compact-button" to="/suppliers" onClick={() => triggerSound('click')}>
                    Open supplier intake
                  </Link>
                </div>
                {invoices.isError ? <div className="query-state query-error">Invoice records could not be loaded.</div> : null}
                {records.length === 0 && (
                  <div className="empty-state">
                    <div className="empty-icon" aria-hidden="true">
                      <DocumentIcon size={20} />
                    </div>
                    <h3>No invoice submissions yet.</h3>
                    <p>Click “Load synthetic demo” above or upload a synthetic PDF from Supplier intake.</p>
                  </div>
                )}
                {records.length > 0 && (
                  <div className="invoice-list">
                    {records.slice(0, 6).map((record) => (
                      <Link
                        className="invoice-row"
                        key={record.id}
                        to={`/suppliers/${record.id}`}
                        onClick={() => triggerSound('click')}
                      >
                        <span className="row-document">PDF</span>
                        <span className="row-main">
                          <strong>{record.invoice_number ?? 'Number not extracted'}</strong>
                          <small>{record.supplier_name ?? 'Supplier not extracted'}</small>
                        </span>
                        <span className={`status-tag status-${record.status.toLowerCase()}`}>{record.status}</span>
                        <span className={`confidence-tag ${record.extraction_confidence}`}>
                          {record.extraction_confidence} confidence
                        </span>
                      </Link>
                    ))}
                  </div>
                )}
              </section>

              <VideoPlayerCard
                src="/media/pipeline-walkthrough.mp4"
                poster="/media/pipeline-poster.png"
                eyebrow="ANIMATED WALKTHROUGH"
                title="4-stage control pipeline"
                description="Interactive offline video preview of encryption, 3-way verification, buyer signing, and atomic lien protection."
              />
            </section>
          </>
        )}
      </div>

      <footer className="page-footer">
        <span>InvoiceShield · Local synthetic prototype</span>
        <span>Every decision leaves a cryptographic trace.</span>
      </footer>
    </main>
  )
}

function NotAvailable({ label }: { label: string }) {
  return (
    <main className="main-content">
      <p className="eyebrow">UNAVAILABLE ROUTE</p>
      <h1>{label}</h1>
      <section className="notice">
        <div className="notice-mark">i</div>
        <div>
          <strong>This workspace route is unavailable.</strong>
          <p>
            Available screens include overview, supplier intake, buyer confirmation, the lender queue, the auditor workspace, and the synthetic Fraud Lab.
          </p>
        </div>
      </section>
    </main>
  )
}

function routeTitle(pathname: string): string {
  if (pathname === '/') return 'Control room overview'
  if (pathname.startsWith('/suppliers/')) return 'Invoice inspection detail'
  if (pathname.startsWith('/suppliers')) return 'Supplier intake'
  if (pathname.startsWith('/lenders')) return 'Lender queue & lien guard'
  if (pathname.startsWith('/audit')) return 'Merkle audit trail'
  if (pathname.startsWith('/fraudlab')) return 'Synthetic Fraud Lab'
  if (pathname.startsWith('/confirm/')) return 'Signed buyer confirmation'
  return 'Workspace'
}

export default function App() {
  const location = useLocation()
  const {
    theme,
    cycleTheme,
    soundOn,
    toggleSound,
    triggerSound,
    sidebarCollapsed,
    toggleSidebar,
    mobileNavOpen,
    setMobileNavOpen,
  } = useAppExperience()

  return (
    <div className={`app-frame${sidebarCollapsed ? ' sidebar-collapsed' : ''}`}>
      <BootSplash />
      <VideoTheaterModal />

      {mobileNavOpen && <div className="mobile-backdrop" onClick={() => setMobileNavOpen(false)} aria-hidden="true" />}

      <aside className={`sidebar${mobileNavOpen ? ' is-open' : ''}`}>
        <div className="sidebar-header">
          <NavLink
            to="/"
            className="brand"
            aria-label="InvoiceShield overview"
            onClick={() => {
              setMobileNavOpen(false)
              triggerSound('click')
            }}
          >
            <span className="brand-icon">
              <ShieldIcon size={30} />
            </span>
            <span className="brand-name">
              Invoice<span>Shield</span>
              <small>FINANCE CONTROLS</small>
            </span>
          </NavLink>
          <button
            type="button"
            className="collapse-btn"
            onClick={toggleSidebar}
            title={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            <PanelCollapseIcon collapsed={sidebarCollapsed} size={16} />
          </button>
        </div>

        <div className="nav-caption">WORKSPACE</div>
        <nav aria-label="Main navigation">
          {areas.map((area) => {
            const Icon = area.icon
            return (
              <NavLink
                key={area.path}
                to={area.path}
                end={area.path === '/'}
                title={area.label}
                onClick={() => {
                  setMobileNavOpen(false)
                  triggerSound('click')
                }}
                className={({ isActive }) => `nav-item${isActive ? ' selected' : ''}`}
              >
                <span className="nav-icon">
                  <Icon size={16} />
                </span>
                <span className="nav-code">{area.code}</span>
                <span className="nav-label">{area.label}</span>
              </NavLink>
            )
          })}
        </nav>

        <div className="sidebar-bottom">
          <span className="environment-dot" />
          <span className="sidebar-env-copy">
            <b>Local environment</b>
            <small>Offline-first prototype</small>
          </span>
        </div>
      </aside>

      <div className="content-column">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="mobile-menu-btn"
              onClick={() => {
                setMobileNavOpen(!mobileNavOpen)
                triggerSound('click')
              }}
              aria-label="Toggle navigation menu"
            >
              <MenuIcon size={18} />
            </button>
            <span className="breadcrumb">
              Workspace <b>/</b> <strong>{routeTitle(location.pathname)}</strong>
            </span>
          </div>

          <div className="topbar-right">
            <button type="button" className="tool-pill" onClick={cycleTheme} title="Switch theme">
              <ThemeIcon size={15} />
              <span>{THEME_LABELS[theme]}</span>
            </button>
            <button
              type="button"
              className={`tool-pill${soundOn ? ' is-active' : ''}`}
              onClick={toggleSound}
              title={soundOn ? 'Mute UI sound effects' : 'Enable UI sound effects'}
              aria-pressed={soundOn}
            >
              <VolumeIcon muted={!soundOn} size={15} />
              <span>{soundOn ? 'SFX On' : 'Muted'}</span>
            </button>
            <span className="simulated-badge">
              <i /> Synthetic data
            </span>
          </div>
        </header>

        <NotificationBar />

        <div className="route-stage" key={location.pathname}>
          <Routes>
            <Route path="/" element={<Overview />} />
            <Route path="/suppliers" element={<SupplierInvoices />} />
            <Route path="/suppliers/:invoiceId" element={<SupplierInvoices />} />
            <Route path="/lenders" element={<LenderQueue />} />
            <Route path="/audit" element={<Auditor />} />
            <Route path="/fraudlab" element={<FraudLab />} />
            <Route path="/confirm/:signedToken" element={<BuyerConfirmation />} />
            <Route path="*" element={<NotAvailable label="Workspace area" />} />
          </Routes>
        </div>
      </div>
    </div>
  )
}
