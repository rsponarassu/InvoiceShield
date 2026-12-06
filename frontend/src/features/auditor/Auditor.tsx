import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useAppExperience } from '../../context/AppExperienceContext'
import { AuditChainGraph } from '../../components/Charts'
import { RouteSkeleton } from '../../components/Loaders'

type Event = {
  id: string
  invoice_id: string | null
  event_type: string
  prev_hash: string | null
  event_hash: string
  payload_hash: string
  created_at: string | null
  merkle_root: string | null
  tx_ref: string | null
}

type ProofReply = {
  event_id: string
  leaf_hash: string
  proof: Array<{ hash: string; side: string }>
  merkle_root: string
  valid: boolean
}

type VerifyReply = {
  valid: boolean
  event_count: number
  batch_count: number
  errors: string[]
}

type AnchorReply = {
  anchored: boolean
  message?: string
  batch_id?: string
  merkle_root?: string
  tx_ref?: string
}

type TamperReply = {
  tampered_event_id: string
  verification: VerifyReply
}

export default function Auditor() {
  const [actionSummary, setActionSummary] = useState<{ title: string; tone: 'ok' | 'warn' | 'error'; details: string; raw?: unknown } | null>(null)
  const [proofResult, setProofResult] = useState<ProofReply | null>(null)
  const [confirmTamper, setConfirmTamper] = useState(false)
  const [busy, setBusy] = useState(false)
  const client = useQueryClient()
  const { pushNotification, triggerSound } = useAppExperience()

  const events = useQuery({
    queryKey: ['audit-events'],
    queryFn: async () => {
      const response = await fetch('/api/audit/events')
      if (!response.ok) throw new Error('Audit events are unavailable.')
      return (await response.json()) as Event[]
    },
  })

  async function runPostAction<T>(path: string, body: object | undefined, onParsed: (data: T) => void) {
    setBusy(true)
    setProofResult(null)
    try {
      const response = await fetch(path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: body ? JSON.stringify(body) : undefined,
      })
      const data = (await response.json().catch(() => null)) as (T & { detail?: string }) | null
      if (!response.ok || !data) throw new Error(data?.detail ?? `Request failed (HTTP ${response.status}).`)
      onParsed(data)
      await client.invalidateQueries({ queryKey: ['audit-events'] })
    } catch (reason) {
      const msg = reason instanceof Error ? reason.message : 'Audit action failed. Try again.'
      setActionSummary({ title: 'Audit request failed', tone: 'error', details: msg })
      pushNotification({ title: 'Audit action failed', detail: msg, level: 'error' })
    } finally {
      setBusy(false)
      setConfirmTamper(false)
    }
  }

  async function verifyInclusionProof(eventId: string) {
    setBusy(true)
    setActionSummary(null)
    try {
      const response = await fetch(`/api/audit/proof/${encodeURIComponent(eventId)}`)
      const data = (await response.json().catch(() => null)) as (ProofReply & { detail?: string }) | null
      if (!response.ok || !data) throw new Error(data?.detail ?? `Proof check failed (HTTP ${response.status}).`)
      setProofResult(data)
      triggerSound(data.valid ? 'seal' : 'alert')
      pushNotification({
        title: data.valid ? 'Merkle inclusion proof valid' : 'Merkle proof invalid',
        detail: `Leaf ${data.leaf_hash.slice(0, 14)}… verified against root ${data.merkle_root.slice(0, 14)}…`,
        level: data.valid ? 'success' : 'error',
      })
    } catch (reason) {
      const msg = reason instanceof Error ? reason.message : 'Could not verify inclusion proof.'
      setActionSummary({ title: 'Proof verification failed', tone: 'error', details: msg })
      pushNotification({ title: 'Proof check failed', detail: msg, level: 'error' })
    } finally {
      setBusy(false)
    }
  }

  const eventList = events.data ?? []

  return (
    <main className="main-content">
      <div className="page-heading">
        <div>
          <p className="eyebrow">AUDIT / MERKLE LEDGER</p>
          <h1>Auditor workspace</h1>
          <p className="intro">Inspect hash-linked synthetic events, build local Merkle anchors, and verify cryptographic inclusion proofs.</p>
        </div>
        <span className="simulated-badge">
          <i /> Local synthetic ledger
        </span>
      </div>

      <section className="visual-feature-banner">
        <div className="visual-feature-copy">
          <p className="eyebrow">CRYPTOGRAPHIC INTEGRITY</p>
          <h2>Tamper-evident hash chains & Merkle inclusion proofs</h2>
          <p>
            Every state change appends a SHA-256 event linked to its predecessor. Unanchored events batch into a binary Merkle tree anchored locally (or on Hardhat).
          </p>
        </div>
        <img className="visual-feature-img" src="/media/merkle-vault.jpg" alt="Binary Merkle tree anchoring encrypted audit records" loading="lazy" />
      </section>

      <div className="workspace-card">
        <div className="section-title">
          <div>
            <p className="eyebrow">INTEGRITY ACTIONS</p>
            <h2>Verify or anchor pending events</h2>
          </div>
          <div className="audit-actions">
            <button
              className="primary-button compact-button"
              disabled={busy}
              onClick={() =>
                void runPostAction<AnchorReply>('/api/audit/anchor', undefined, (data) => {
                  if (data.anchored) {
                    setActionSummary({
                      title: 'Merkle batch anchored',
                      tone: 'ok',
                      details: `Root ${data.merkle_root?.slice(0, 20)}… committed (${data.tx_ref ?? 'local'}).`,
                      raw: data,
                    })
                    pushNotification({
                      title: 'Merkle batch anchored',
                      detail: `Tx ref ${data.tx_ref?.slice(0, 22) ?? 'local'}…`,
                      level: 'success',
                    })
                  } else {
                    setActionSummary({
                      title: 'No pending events',
                      tone: 'warn',
                      details: data.message ?? 'All events are already anchored.',
                      raw: data,
                    })
                    triggerSound('click')
                  }
                })
              }
            >
              {busy ? 'Working…' : 'Anchor pending'}
            </button>
            <button
              className="secondary-button"
              disabled={busy}
              onClick={() =>
                void runPostAction<VerifyReply>('/api/audit/verify', {}, (data) => {
                  setActionSummary({
                    title: data.valid ? 'Full hash chain & Merkle roots verified' : 'Integrity violation detected',
                    tone: data.valid ? 'ok' : 'error',
                    details: `${data.event_count} events across ${data.batch_count} batches.${data.errors.length ? ` Errors: ${data.errors.join(' | ')}` : ''}`,
                    raw: data,
                  })
                  pushNotification({
                    title: data.valid ? 'Audit chain valid' : 'Audit tamper detected',
                    detail: `${data.event_count} events checked.`,
                    level: data.valid ? 'success' : 'error',
                  })
                })
              }
            >
              Verify chain
            </button>
            {!confirmTamper ? (
              <button
                className="secondary-button danger-outline"
                disabled={busy || eventList.length === 0}
                onClick={() => {
                  setConfirmTamper(true)
                  triggerSound('alert')
                }}
              >
                Simulate tamper…
              </button>
            ) : (
              <div className="confirm-tamper-group">
                <button
                  className="secondary-button danger-solid"
                  disabled={busy}
                  onClick={() =>
                    void runPostAction<TamperReply>('/api/audit/tamper-test', undefined, (data) => {
                      setActionSummary({
                        title: 'Simulated tamper injected & caught',
                        tone: 'error',
                        details: `Modified event ${data.tampered_event_id}. Verification valid: ${String(data.verification.valid)}. Errors: ${data.verification.errors.join(' | ')}`,
                        raw: data,
                      })
                      pushNotification({
                        title: 'Tamper simulation detected',
                        detail: `Event ${data.tampered_event_id.slice(0, 8)}… failed hash check.`,
                        level: 'error',
                      })
                    })
                  }
                >
                  Confirm tamper test
                </button>
                <button className="text-button" type="button" onClick={() => setConfirmTamper(false)}>
                  Cancel
                </button>
              </div>
            )}
          </div>
        </div>

        {actionSummary && (
          <div className={`audit-summary-banner tone-${actionSummary.tone}`} role="status" aria-live="polite">
            <div>
              <strong>{actionSummary.title}</strong>
              <p>{actionSummary.details}</p>
            </div>
            {actionSummary.raw !== undefined && (
              <details>
                <summary>Raw payload</summary>
                <pre className="audit-result">{JSON.stringify(actionSummary.raw, null, 2)}</pre>
              </details>
            )}
          </div>
        )}

        {proofResult && (
          <div className={`audit-summary-banner tone-${proofResult.valid ? 'ok' : 'error'}`} role="status">
            <div>
              <strong>{proofResult.valid ? 'Merkle inclusion proof verified ✓' : 'Merkle inclusion proof failed'}</strong>
              <p>
                Event <code>{proofResult.event_id}</code> · Leaf <code>{proofResult.leaf_hash.slice(0, 18)}…</code> · Root{' '}
                <code>{proofResult.merkle_root.slice(0, 18)}…</code> ({proofResult.proof.length} sibling nodes)
              </p>
            </div>
          </div>
        )}

        {events.isPending && <RouteSkeleton rows={3} />}
        {events.isError && (
          <div className="query-state query-error" role="alert">
            {events.error.message}{' '}
            <button className="text-button" onClick={() => void events.refetch()}>
              Retry
            </button>
          </div>
        )}
        {!events.isPending && eventList.length === 0 && (
          <div className="empty-state">
            <h3>No audit events yet</h3>
            <p>Submit a synthetic invoice or load demo data from Overview to generate hash-chained events.</p>
          </div>
        )}
        {eventList.length > 0 && <AuditChainGraph events={eventList} />}
      </div>

      <div className="audit-events-stack">
        {eventList.map((event) => (
          <article className="workspace-card audit-event" key={event.id}>
            <div className="section-title">
              <div>
                <p className="eyebrow">{event.event_type}</p>
                <h2>{event.invoice_id ?? 'Detached / system event'}</h2>
              </div>
              <time>{event.created_at ? new Date(event.created_at).toLocaleString() : 'Legacy timestamp unavailable'}</time>
            </div>
            <div className="audit-hash-grid">
              <p>
                <b>Previous</b> <code>{event.prev_hash ?? '— genesis —'}</code>
              </p>
              <p>
                <b>Event</b> <code>{event.event_hash}</code>
              </p>
              <p>
                <b>Payload</b> <code>{event.payload_hash}</code>
              </p>
              <p>
                <b>Merkle root</b> <code>{event.merkle_root ?? 'Pending anchor'}</code> {event.tx_ref && <small>{event.tx_ref}</small>}
              </p>
            </div>
            <button
              className="secondary-button"
              disabled={busy || !event.merkle_root}
              onClick={() => void verifyInclusionProof(event.id)}
            >
              Verify inclusion proof
            </button>
          </article>
        ))}
      </div>

      <footer className="page-footer">
        <span>InvoiceShield · Tamper-evident audit trail</span>
        <span>Local anchors are synthetic prototype records, not public mainnet transactions.</span>
      </footer>
    </main>
  )
}
