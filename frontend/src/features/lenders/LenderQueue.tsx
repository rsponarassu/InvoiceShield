import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useAppExperience } from '../../context/AppExperienceContext'
import { RouteSkeleton } from '../../components/Loaders'
import { RiskDimensionsChart, RiskScoreGauge } from '../../components/Charts'

type VerificationResult = {
  check_name: string
  outcome: 'pass' | 'warn' | 'fail'
  evidence: { summary: string }
}

type RiskDimension = {
  name: string
  weight: number
  score: number
  weighted_contribution: number
}

type LenderInvoice = {
  id: string
  status: string
  invoice_number: string | null
  invoice_date: string | null
  supplier_name: string | null
  buyer_name: string | null
  currency: string
  amount: string | null
  verification_results: VerificationResult[]
  deduplication: {
    file_sha256: string
    perceptual_hash: string | null
    exact_duplicate: boolean
    possible_duplicate: boolean
    similarity: number | null
  } | null
  risk_assessment?: {
    trust_score: number | null
    tier: string
    score_status: string
    coverage: number
    confidence_label: string
    dimensions?: RiskDimension[]
    expected_loss: string | null
    reason_codes: string[]
  } | null
  offer?: { advance_rate: string; advance_amount: string; fee: string } | null
}

type FinanceReply = { status: string; lien_state: string; lender_ref: string }
type ApiError = { detail?: string }
type CardFeedback = { type: 'success' | 'error'; text: string }

async function fetchQueue(): Promise<LenderInvoice[]> {
  const response = await fetch('/api/lenders/queue')
  if (!response.ok) throw new Error('Could not load the lender queue.')
  return response.json() as Promise<LenderInvoice[]>
}

export default function LenderQueue() {
  const queryClient = useQueryClient()
  const { pushNotification, triggerSound } = useAppExperience()
  const [feedbackByInvoice, setFeedbackByInvoice] = useState<Record<string, CardFeedback>>({})
  const [pendingInvoiceId, setPendingInvoiceId] = useState<string | null>(null)

  const queue = useQuery({ queryKey: ['lender-queue'], queryFn: fetchQueue })

  const finance = useMutation({
    mutationFn: async ({ invoiceId, lender }: { invoiceId: string; lender: string }) => {
      setPendingInvoiceId(invoiceId)
      const response = await fetch(`/api/invoices/${invoiceId}/finance`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ lender_ref: lender }),
      })
      if (!response.ok) {
        const error = (await response.json().catch(() => null)) as ApiError | null
        throw new Error(error?.detail ?? `Financing request failed (HTTP ${response.status}).`)
      }
      return response.json() as Promise<FinanceReply>
    },
    onSuccess: async (reply, variables) => {
      setFeedbackByInvoice((prev) => ({
        ...prev,
        [variables.invoiceId]: {
          type: 'success',
          text: `Lien claimed by ${reply.lender_ref}. State: ${reply.lien_state} · Invoice status: ${reply.status}.`,
        },
      }))
      triggerSound('seal')
      pushNotification({
        title: `Lien claimed (${reply.lender_ref})`,
        detail: `Invoice commitment locked atomically (${reply.lien_state}).`,
        level: 'success',
      })
      await queryClient.invalidateQueries({ queryKey: ['lender-queue'] })
      await queryClient.invalidateQueries({ queryKey: ['invoices'] })
      await queryClient.invalidateQueries({ queryKey: ['invoice', variables.invoiceId] })
      await queryClient.invalidateQueries({ queryKey: ['audit-events'] })
    },
    onError: (err, variables) => {
      const msg = err instanceof Error ? err.message : 'Financing request failed.'
      setFeedbackByInvoice((prev) => ({
        ...prev,
        [variables.invoiceId]: {
          type: 'error',
          text: `HTTP 409 / Blocked: ${msg}`,
        },
      }))
      pushNotification({
        title: `Double financing blocked (${variables.lender})`,
        detail: msg,
        level: 'warning',
      })
    },
    onSettled: () => setPendingInvoiceId(null),
  })

  return (
    <main className="main-content lender-content">
      <div className="page-heading">
        <div>
          <p className="eyebrow">LENDER WORKSPACE / ATOMIC LIEN GUARD</p>
          <h1>Review the score and offer before claiming a lien.</h1>
          <p className="intro">Confirmed synthetic invoices, weighted dimension telemetry, illustrative terms, and the local cross-lender lien registry.</p>
        </div>
      </div>

      <section className="synthetic-warning" role="note">
        <span className="warning-mark">!</span>
        <p>
          <strong>Synthetic demo only; no authentication is implemented.</strong> Lender references are labels, not verified identities. The local registry enforces one active lien per commitment and rejects duplicate claims with HTTP 409.
        </p>
      </section>

      <section className="workspace-card lender-queue">
        <div className="section-title">
          <div>
            <p className="eyebrow">ELIGIBLE RECORDS</p>
            <h2>Offer-ready & financed invoices</h2>
          </div>
          <span className="count-badge">{queue.data?.length ?? 0} records</span>
        </div>

        {queue.isPending && <RouteSkeleton rows={3} />}
        {queue.isError && <div className="query-state query-error">{queue.error.message}</div>}
        {queue.data?.length === 0 && (
          <div className="query-state">
            No offer-ready invoices are eligible yet. Upload a complete synthetic invoice (or seed one from Overview) and record buyer acceptance.
          </div>
        )}

        {queue.data && queue.data.length > 0 && (
          <div className="lender-record-list">
            {queue.data.map((invoice) => {
              const isBusy = finance.isPending && pendingInvoiceId === invoice.id
              const feedback = feedbackByInvoice[invoice.id]
              const dedup = invoice.deduplication

              return (
                <article className="lender-record" key={invoice.id}>
                  <div className="lender-record-heading">
                    <div>
                      <p className="eyebrow">
                        {invoice.invoice_number ?? 'INVOICE NUMBER UNAVAILABLE'} · {invoice.invoice_date ?? 'DATE UNKNOWN'}
                      </p>
                      <h3>{invoice.supplier_name ?? 'Supplier not extracted'}</h3>
                      <p className="lender-buyer">
                        Buyer: {invoice.buyer_name ?? 'Not extracted'} · {invoice.currency} {invoice.amount ?? 'amount unavailable'}
                      </p>
                    </div>
                    <span className={`status-tag status-${invoice.status.toLowerCase()}`}>{invoice.status}</span>
                  </div>

                  <div className="lender-signal-row">
                    <div>
                      <strong>Duplicate signal</strong>
                      <span>
                        {dedup?.exact_duplicate
                          ? 'Exact match found'
                          : dedup?.possible_duplicate
                            ? `Possible near duplicate · ${Math.round((dedup.similarity ?? 0) * 100)}% similarity`
                            : 'No matching candidate found'}
                      </span>
                    </div>
                    <div>
                      <strong>File SHA-256</strong>
                      <code>{dedup?.file_sha256.slice(0, 24) ?? 'Unavailable'}…</code>
                    </div>
                    <div>
                      <strong>Perceptual hash</strong>
                      <code>{dedup?.perceptual_hash ?? 'Unavailable'}</code>
                    </div>
                  </div>

                  <div className="lender-checks">
                    {invoice.verification_results.map((check) => (
                      <div className="lender-check" key={check.check_name}>
                        <span className={`verification-outcome ${check.outcome}`}>{check.outcome}</span>
                        <span>
                          <strong>{check.check_name.replace(/_/g, ' ')}</strong>
                          <small>{check.evidence.summary}</small>
                        </span>
                      </div>
                    ))}
                  </div>

                  {invoice.risk_assessment && (
                    <section className="verification-panel lender-risk-panel">
                      <div className="risk-summary-split">
                        <RiskScoreGauge
                          score={invoice.risk_assessment.trust_score}
                          tier={invoice.risk_assessment.tier}
                          coverage={invoice.risk_assessment.coverage}
                          confidenceLabel={invoice.risk_assessment.confidence_label}
                        />
                        <div className="risk-summary-details">
                          {invoice.risk_assessment.dimensions && (
                            <RiskDimensionsChart dimensions={invoice.risk_assessment.dimensions} />
                          )}
                          <ul>
                            {invoice.risk_assessment.reason_codes.map((reason, index) => (
                              <li key={`${index}-${reason}`}>{reason}</li>
                            ))}
                          </ul>
                          {invoice.risk_assessment.expected_loss && (
                            <p className="expected-loss-line">
                              Expected loss: {invoice.currency} {invoice.risk_assessment.expected_loss} (synthetic estimate).
                            </p>
                          )}
                        </div>
                      </div>
                    </section>
                  )}

                  {invoice.offer && (
                    <p className="offer-callout">
                      Illustrative offer: <strong>{invoice.offer.advance_rate}% advance</strong> ({invoice.currency} {invoice.offer.advance_amount}); fee {invoice.currency} {invoice.offer.fee}.
                    </p>
                  )}

                  <div className="lender-actions">
                    <button
                      className="primary-button"
                      type="button"
                      disabled={isBusy}
                      onClick={() => finance.mutate({ invoiceId: invoice.id, lender: 'Lender A' })}
                    >
                      {isBusy ? 'Claiming lien…' : 'Finance as Lender A'}
                    </button>
                    <button
                      className="secondary-button"
                      type="button"
                      disabled={isBusy}
                      onClick={() => finance.mutate({ invoiceId: invoice.id, lender: 'Lender B' })}
                    >
                      Try again as Lender B
                    </button>
                  </div>

                  {feedback && (
                    <p className={`finance-feedback ${feedback.type === 'success' ? 'finance-success' : 'finance-error'}`} role={feedback.type === 'error' ? 'alert' : 'status'}>
                      {feedback.text}
                    </p>
                  )}
                  {invoice.status === 'FINANCED' && !feedback && (
                    <p className="finance-feedback">A lien is already recorded. A second lender attempt will be rejected with HTTP 409.</p>
                  )}
                </article>
              )
            })}
          </div>
        )}
      </section>

      <footer className="page-footer">
        <span>InvoiceShield · Atomic cross-lender lien guard</span>
        <span>Commitments are HMAC-SHA256 keyed; raw invoice data stays off-registry.</span>
      </footer>
    </main>
  )
}
