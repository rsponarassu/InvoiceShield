import { useMutation, useQuery } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import { useAppExperience } from '../../context/AppExperienceContext'
import { RiskScoreGauge } from '../../components/Charts'
import { RouteSkeleton } from '../../components/Loaders'

type BuyerInvoice = {
  invoice_id: string
  status: string
  invoice_number: string | null
  invoice_date: string | null
  supplier_name: string | null
  buyer_name: string | null
  currency: string
  amount: string | null
  source_label: string
}

type DecisionReply = {
  status: string
  decision: string
  risk_assessment: { trust_score: number | null; tier: string; coverage: number; confidence_label: string } | null
  offer: { advance_rate: string; fee: string } | null
}

export default function BuyerConfirmation() {
  const { signedToken = '' } = useParams()
  const { pushNotification, triggerSound } = useAppExperience()
  const base = `/api/confirm/${encodeURIComponent(signedToken)}`

  const invoice = useQuery({
    queryKey: ['buyer-confirmation', signedToken],
    queryFn: async () => {
      const response = await fetch(base)
      const body = (await response.json().catch(() => null)) as { detail?: string } | null
      if (!response.ok) throw new Error(body?.detail ?? 'This link could not be validated.')
      return body as BuyerInvoice
    },
    enabled: Boolean(signedToken),
    retry: false,
  })

  const decision = useMutation({
    mutationFn: async (value: 'accept' | 'dispute') => {
      const response = await fetch(base, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ decision: value }),
      })
      const body = (await response.json().catch(() => null)) as DecisionReply | { detail?: string } | null
      if (!response.ok) throw new Error((body as { detail?: string } | null)?.detail ?? 'The decision could not be recorded.')
      return body as DecisionReply
    },
    onSuccess: (data) => {
      if (data.decision === 'accepted') {
        triggerSound('seal')
        pushNotification({
          title: 'Buyer accepted synthetic invoice',
          detail: `Risk tier: ${data.risk_assessment?.tier ?? data.status}.`,
          level: 'success',
        })
      } else {
        pushNotification({
          title: 'Buyer disputed invoice',
          detail: 'Invoice moved to DISPUTED; no financing offer created.',
          level: 'warning',
        })
      }
    },
    onError: (err) => {
      pushNotification({
        title: 'Confirmation submission failed',
        detail: err instanceof Error ? err.message : 'Unable to record decision.',
        level: 'error',
      })
    },
  })

  return (
    <main className="main-content buyer-content">
      <div className="page-heading">
        <div>
          <p className="eyebrow">BUYER CONFIRMATION / SIGNED LINK</p>
          <h1>Confirm the invoice summary.</h1>
          <p className="intro">This one-time HMAC link expires after seven days. Confirm only synthetic demo records.</p>
        </div>
      </div>

      <section className="synthetic-warning" role="note">
        <span className="warning-mark">!</span>
        <p>
          <strong>Simulated invoice data only.</strong> This local prototype does not contact the supplier or verify your identity.
        </p>
      </section>

      {invoice.isPending && <RouteSkeleton rows={2} />}
      {invoice.isError && (
        <section className="workspace-card query-error query-state" role="alert">
          {invoice.error.message}
        </section>
      )}

      {invoice.data && !decision.data && (
        <section className="workspace-card buyer-summary">
          <div className="section-title">
            <div>
              <p className="eyebrow">INVOICE SUMMARY · {invoice.data.source_label}</p>
              <h2>{invoice.data.invoice_number ?? 'Invoice number unavailable'}</h2>
            </div>
            <span className="status-tag">{invoice.data.status}</span>
          </div>
          <dl className="detail-fields">
            <div className="detail-field">
              <dt>Supplier</dt>
              <dd>{invoice.data.supplier_name ?? 'Not available'}</dd>
            </div>
            <div className="detail-field">
              <dt>Buyer</dt>
              <dd>{invoice.data.buyer_name ?? 'Not available'}</dd>
            </div>
            <div className="detail-field">
              <dt>Invoice date</dt>
              <dd>{invoice.data.invoice_date ?? 'Not available'}</dd>
            </div>
            <div className="detail-field">
              <dt>Amount</dt>
              <dd>
                {invoice.data.currency} {invoice.data.amount ?? 'Not available'}
              </dd>
            </div>
          </dl>
          <div className="buyer-action-box">
            <p>Choose Accept if this summary matches the synthetic demo invoice, or Dispute if it does not.</p>
            <div className="lender-actions">
              <button className="primary-button" type="button" disabled={decision.isPending} onClick={() => decision.mutate('accept')}>
                {decision.isPending ? 'Recording…' : 'Accept invoice'}
              </button>
              <button className="secondary-button" type="button" disabled={decision.isPending} onClick={() => decision.mutate('dispute')}>
                Dispute invoice
              </button>
            </div>
            {decision.isError && (
              <p role="alert" className="finance-feedback finance-error">
                {decision.error.message}
              </p>
            )}
          </div>
        </section>
      )}

      {decision.data && (
        <section className="workspace-card">
          <div className="section-title">
            <div>
              <p className="eyebrow">DECISION RECORDED</p>
              <h2>{decision.data.decision === 'accepted' ? 'Invoice accepted' : 'Invoice disputed'}</h2>
            </div>
            <span className={`status-tag status-${decision.data.status.toLowerCase()}`}>{decision.data.status}</span>
          </div>
          <div className="buyer-result-body">
            {decision.data.risk_assessment && (
              <RiskScoreGauge
                score={decision.data.risk_assessment.trust_score}
                tier={decision.data.risk_assessment.tier}
                coverage={decision.data.risk_assessment.coverage}
                confidenceLabel={decision.data.risk_assessment.confidence_label}
              />
            )}
            {decision.data.offer && (
              <p className="offer-callout">
                Illustrative offer: <strong>{decision.data.offer.advance_rate}% advance</strong>; fee {invoice.data?.currency} {decision.data.offer.fee}.
              </p>
            )}
          </div>
        </section>
      )}

      <footer className="page-footer">
        <span>InvoiceShield · Offline synthetic prototype</span>
        <span>No real buyer-history data used.</span>
      </footer>
    </main>
  )
}
