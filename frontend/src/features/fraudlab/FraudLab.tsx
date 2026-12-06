import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useAppExperience } from '../../context/AppExperienceContext'
import { FraudConfusionVisual } from '../../components/Charts'
import { PipelineLoader, RouteSkeleton } from '../../components/Loaders'
import { VideoPlayerCard } from '../../components/MediaShowcase'

type Metrics = { tp: number; fp: number; fn: number; tn: number; precision: number; recall: number }
type AttackRow = { attack_type: string; cases: number; tp: number; fp: number; fn: number; tn: number; detected: boolean }
type CaseRow = { case_id: string; attack_type: string; actual_attack: boolean; detected: boolean; detection_signals: string[] }
type Result = {
  has_results?: boolean
  label: string
  run_id?: string
  created_at?: string
  case_count?: number
  metrics?: Metrics
  attack_types?: AttackRow[]
  cases?: CaseRow[]
  limitations?: string[]
}

function title(value: string) {
  return value.split('_').join(' ').replace(/\b\w/g, (letter: string) => letter.toUpperCase())
}

function percent(value: number) {
  return `${(value * 100).toFixed(0)}%`
}

export default function FraudLab() {
  const client = useQueryClient()
  const { pushNotification } = useAppExperience()
  const [error, setError] = useState('')

  const results = useQuery({
    queryKey: ['fraudlab-results'],
    queryFn: async () => {
      const response = await fetch('/api/fraudlab/results')
      if (!response.ok) throw new Error('Could not load Fraud Lab results.')
      return (await response.json()) as Result
    },
  })

  const run = useMutation({
    mutationFn: async () => {
      const response = await fetch('/api/fraudlab/run', { method: 'POST' })
      const data = (await response.json()) as Result & { detail?: string }
      if (!response.ok) throw new Error(data.detail ?? 'The synthetic run failed.')
      return data
    },
    onSuccess: async (data) => {
      setError('')
      await client.invalidateQueries({ queryKey: ['fraudlab-results'] })
      pushNotification({
        title: 'Synthetic Fraud Lab completed',
        detail: `${data.case_count ?? 7} cases evaluated · Precision ${percent(data.metrics?.precision ?? 1)} · Recall ${percent(data.metrics?.recall ?? 1)}`,
        level: 'success',
      })
    },
    onError: (reason) => {
      const msg = reason instanceof Error ? reason.message : 'The synthetic run failed.'
      setError(msg)
      pushNotification({ title: 'Fraud Lab run failed', detail: msg, level: 'error' })
    },
  })

  const result = results.data

  return (
    <main className="main-content">
      <div className="page-heading">
        <div>
          <p className="eyebrow">FRAUD LAB / SYNTHETIC EVALUATION</p>
          <h1>Run synthetic attack cases</h1>
          <p className="intro">Exercise deterministic verification and duplicate-detection rules against generated adversarial PDFs.</p>
        </div>
        <span className="simulated-badge">
          <i /> Synthetic set only
        </span>
      </div>

      <section className="visual-feature-banner">
        <div className="visual-feature-copy">
          <p className="eyebrow">ADVERSARIAL RADAR</p>
          <h2>1 clean baseline + 6 generated attack fixtures</h2>
          <p>
            Evaluates exact duplicates, MinHash near-duplicates, inflated PO amounts, missing delivery receipts, supplier-mismatched POs, and edited PDF metadata in isolated temp storage.
          </p>
          <button className="primary-button" onClick={() => run.mutate()} disabled={run.isPending}>
            {run.isPending ? 'Running synthetic cases…' : 'Run Fraud Lab'}
          </button>
        </div>
        <img className="visual-feature-img" src="/media/fraud-radar.jpg" alt="Fraud anomaly radar scanning document layers" loading="lazy" />
      </section>

      <section className="workspace-card fraud-control-card">
        <div className="lab-intro">
          <PipelineLoader
            active={run.isPending}
            title="Executing synthetic attack suite"
            steps={[
              'Generating clean & adversarial PDFs',
              'Running SHA-256 & MinHash similarity',
              'Checking 3-way PO/receipt arithmetic',
              'Computing precision & recall matrix',
            ]}
          />
          {error && (
            <div className="query-state query-error" role="alert">
              {error}
            </div>
          )}
          {results.isError && <div className="query-state query-error">Saved results could not be loaded.</div>}
          {results.isPending && <RouteSkeleton rows={3} />}
        </div>
      </section>

      {result?.has_results && result.metrics && (
        <>
          <section className="metrics fraud-metrics" aria-label="Synthetic benchmark metrics">
            <article className="metric-card">
              <span className="metric-label">Precision</span>
              <strong>{percent(result.metrics.precision)}</strong>
              <span className="metric-foot">
                {result.metrics.tp} true positives / {result.metrics.tp + result.metrics.fp} detected
              </span>
            </article>
            <article className="metric-card">
              <span className="metric-label">Recall</span>
              <strong>{percent(result.metrics.recall)}</strong>
              <span className="metric-foot">
                {result.metrics.tp} detected / {result.metrics.tp + result.metrics.fn} attacks
              </span>
            </article>
            <article className="metric-card">
              <span className="metric-label">Cases evaluated</span>
              <strong>{result.case_count}</strong>
              <span className="metric-foot">{result.label}</span>
            </article>
          </section>

          <section className="workspace-card fraud-results">
            <div className="section-title">
              <div>
                <p className="eyebrow">CONFUSION MATRIX & DETECTION RATES</p>
                <h2>Visual benchmark summary</h2>
              </div>
              <small>{result.created_at ? new Date(result.created_at).toLocaleString() : 'Latest saved run'}</small>
            </div>
            <FraudConfusionVisual metrics={result.metrics} />

            <div className="table-scroll">
              <table className="fraud-table">
                <thead>
                  <tr>
                    <th>Attack type</th>
                    <th>Cases</th>
                    <th>TP</th>
                    <th>FP</th>
                    <th>FN</th>
                    <th>TN</th>
                    <th>Result</th>
                  </tr>
                </thead>
                <tbody>
                  {result.attack_types?.map((row) => (
                    <tr key={row.attack_type}>
                      <td>{title(row.attack_type)}</td>
                      <td>{row.cases}</td>
                      <td>{row.tp}</td>
                      <td>{row.fp}</td>
                      <td>{row.fn}</td>
                      <td>{row.tn}</td>
                      <td>
                        <span className={`fraud-pill ${row.detected ? 'detected' : 'missed'}`}>
                          {row.detected ? 'Detected' : 'Missed'}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="section-title case-heading">
              <div>
                <p className="eyebrow">CASE EVIDENCE</p>
                <h2>Rule signals observed</h2>
              </div>
            </div>
            <div className="fraud-case-list">
              {result.cases?.map((item) => (
                <article className="fraud-case" key={item.case_id}>
                  <div>
                    <strong>{title(item.attack_type)}</strong>
                    <small>{item.actual_attack ? 'Ground truth: attack' : 'Ground truth: clean reference'}</small>
                  </div>
                  <span className={`fraud-pill ${item.detected ? 'detected' : 'missed'}`}>
                    {item.detected ? 'Detected' : 'Not detected'}
                  </span>
                  <p>{item.detection_signals.length ? item.detection_signals.join(' · ') : 'No warning or failure signals.'}</p>
                </article>
              ))}
            </div>
            <div className="lab-limitations">
              <strong>Interpretation:</strong> {result.limitations?.join(' ')}
            </div>
          </section>
        </>
      )}

      <VideoPlayerCard
        src="/media/fraud-shield-demo.mp4"
        poster="/media/fraud-poster.png"
        eyebrow="SIMULATION VISUALIZATION"
        title="6-vector attack radar simulation"
        description="Offline motion walkthrough showing how InvoiceShield flags exact duplicates, near-duplicates, PO mismatches, and metadata edits."
      />

      <footer className="page-footer">
        <span>InvoiceShield · Synthetic Fraud Lab</span>
        <span>Not a real-world fraud accuracy benchmark; generated locally in temporary storage.</span>
      </footer>
    </main>
  )
}
