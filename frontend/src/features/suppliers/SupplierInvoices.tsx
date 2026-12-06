import { useQuery, useMutation, useQueryClient, type UseQueryResult } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useAppExperience } from '../../context/AppExperienceContext'
import { PipelineLoader, RouteSkeleton } from '../../components/Loaders'
import { RiskDimensionsChart, RiskScoreGauge } from '../../components/Charts'

type InvoiceSummary = {
  id: string
  status: string
  invoice_number: string | null
  invoice_date: string | null
  supplier_name: string | null
  buyer_name: string | null
  currency: string
  amount: string | null
  extraction_confidence: 'high' | 'low'
}

type DocumentInfo = {
  id: string
  type: string
  filename: string
  sha256: string
  size_bytes: number
  encrypted: boolean
}

type LineItem = {
  description: string
  quantity: string
  unit_price: string
  line_total: string
}

type VerificationResult = {
  check_name: string
  outcome: 'pass' | 'warn' | 'fail'
  weight: number
  evidence: {
    summary: string
    warnings?: string[]
    failures?: string[]
    notes?: string[]
    comparisons?: Record<string, unknown>[]
  }
}

type RiskDimension = {
  name: string
  weight: number
  score: number
  weighted_contribution: number
}

type InvoiceDetail = InvoiceSummary & {
  supplier_tax_id: string | null
  buyer_tax_id: string | null
  extraction_errors: string[]
  extraction: {
    subtotal: string | null
    tax_amount: string | null
    total_amount: string | null
    missing_fields: string[]
    extractor: string
  }
  documents: DocumentInfo[]
  line_items: LineItem[]
  verification_results: VerificationResult[]
  buyer_confirmation?: { state: string; confirmed_at: string | null } | null
  risk_assessment?: {
    trust_score: number | null
    tier: string
    score_status: string
    coverage: number
    confidence_label: string
    dimensions?: RiskDimension[]
    reason_codes: string[]
    expected_loss: string | null
    source_label: string
  } | null
  offer?: {
    tier: string
    advance_rate: string
    advance_amount: string
    fee: string
    source_label: string
  } | null
}

type UploadFields = {
  invoice: File | null
  purchase_order: File | null
  delivery_receipt: File | null
}

const MAX_PDF_BYTES = 10 * 1024 * 1024

async function fetchInvoices(): Promise<InvoiceSummary[]> {
  const response = await fetch('/api/invoices')
  if (!response.ok) throw new Error('Could not load invoices.')
  return response.json() as Promise<InvoiceSummary[]>
}

function formatMoney(currency: string, amount: string | null) {
  if (!amount) return 'Not extracted'
  const num = Number(amount)
  if (!Number.isFinite(num)) return `${currency} ${amount}`
  return `${currency} ${num.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

function FileDrop({
  title,
  help,
  file,
  onChange,
  onInvalid,
  required = false,
}: {
  title: string
  help: string
  file: File | null
  onChange: (value: File | null) => void
  onInvalid: (message: string) => void
  required?: boolean
}) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)

  const takeFile = (candidate?: File) => {
    if (!candidate) return
    if (!candidate.name.toLowerCase().endsWith('.pdf')) {
      onInvalid(`${title} must be a .pdf file.`)
      return
    }
    if (candidate.size > MAX_PDF_BYTES) {
      onInvalid(`${title} exceeds the 10 MiB upload limit.`)
      return
    }
    onChange(candidate)
  }

  return (
    <div
      className={`file-drop${dragging ? ' is-dragging' : ''}${file ? ' has-file' : ''}`}
      role="button"
      tabIndex={0}
      aria-label={`${title} PDF dropzone`}
      onClick={() => {
        if (!file) inputRef.current?.click()
      }}
      onKeyDown={(event) => {
        if ((event.key === 'Enter' || event.key === ' ') && !file) {
          event.preventDefault()
          inputRef.current?.click()
        }
      }}
      onDragOver={(event) => {
        event.preventDefault()
        setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(event) => {
        event.preventDefault()
        setDragging(false)
        takeFile(event.dataTransfer.files[0])
      }}
    >
      <input
        ref={inputRef}
        className="visually-hidden"
        type="file"
        accept="application/pdf,.pdf"
        required={required}
        onChange={(event) => takeFile(event.currentTarget.files?.[0])}
      />
      <div className="file-drop-icon" aria-hidden="true">
        {file ? '✓' : '+'}
      </div>
      <div className="file-drop-copy">
        <strong>
          {title}
          {required && <span className="required-mark"> *</span>}
        </strong>
        <span>{file ? `${file.name} (${(file.size / 1024).toFixed(1)} KB)` : help}</span>
      </div>
      {file ? (
        <button
          type="button"
          className="text-button"
          onClick={(event) => {
            event.stopPropagation()
            onChange(null)
            if (inputRef.current) inputRef.current.value = ''
          }}
        >
          Remove
        </button>
      ) : (
        <button
          type="button"
          className="browse-button"
          onClick={(event) => {
            event.stopPropagation()
            inputRef.current?.click()
          }}
        >
          Browse
        </button>
      )}
    </div>
  )
}

export default function SupplierInvoices() {
  const { invoiceId } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { pushNotification, triggerSound } = useAppExperience()
  const [files, setFiles] = useState<UploadFields>({ invoice: null, purchase_order: null, delivery_receipt: null })
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [confirmationPath, setConfirmationPath] = useState<string | null>(null)

  const listQuery = useQuery({ queryKey: ['invoices'], queryFn: fetchInvoices })
  const detailQuery = useQuery({
    queryKey: ['invoice', invoiceId],
    enabled: Boolean(invoiceId),
    queryFn: async () => {
      const response = await fetch(`/api/invoices/${invoiceId}`)
      if (response.status === 404) throw new Error('Invoice record not found.')
      if (!response.ok) throw new Error('Could not load invoice details.')
      return response.json() as Promise<InvoiceDetail>
    },
  })

  const uploadMutation = useMutation({
    mutationFn: async () => {
      if (!files.invoice) throw new Error('Choose an invoice PDF to continue.')
      const payload = new FormData()
      payload.append('invoice', files.invoice)
      if (files.purchase_order) payload.append('purchase_order', files.purchase_order)
      if (files.delivery_receipt) payload.append('delivery_receipt', files.delivery_receipt)
      const response = await fetch('/api/invoices', { method: 'POST', body: payload })
      if (!response.ok) {
        const errorBody = (await response.json().catch(() => null)) as { detail?: string } | null
        throw new Error(errorBody?.detail ?? 'Upload could not be completed.')
      }
      return response.json() as Promise<InvoiceDetail>
    },
    onSuccess: async (record) => {
      setUploadError(null)
      setFiles({ invoice: null, purchase_order: null, delivery_receipt: null })
      await queryClient.invalidateQueries({ queryKey: ['invoices'] })
      await queryClient.invalidateQueries({ queryKey: ['invoice', record.id] })
      await queryClient.invalidateQueries({ queryKey: ['audit-events'] })
      pushNotification({
        title: `Invoice ${record.invoice_number ?? record.id.slice(0, 8)} ${record.status.toLowerCase()}`,
        detail: `Encrypted & checked (${record.extraction_confidence} confidence).`,
        level: record.status === 'FLAGGED' ? 'warning' : 'success',
      })
      navigate(`/suppliers/${record.id}`)
    },
    onError: (error) => {
      const msg = error instanceof Error ? error.message : 'Upload failed.'
      setUploadError(msg)
      pushNotification({ title: 'Upload failed', detail: msg, level: 'error' })
    },
  })

  const confirmationMutation = useMutation({
    mutationFn: async (id: string) => {
      const response = await fetch(`/api/invoices/${id}/confirmation-link`, { method: 'POST' })
      const body = (await response.json().catch(() => null)) as { confirmation_path?: string; detail?: string } | null
      if (!response.ok) throw new Error(body?.detail ?? 'Could not issue confirmation link.')
      return body?.confirmation_path ?? ''
    },
    onSuccess: async (path) => {
      setConfirmationPath(path)
      await queryClient.invalidateQueries({ queryKey: ['invoices'] })
      await queryClient.invalidateQueries({ queryKey: ['invoice', invoiceId] })
      await queryClient.invalidateQueries({ queryKey: ['audit-events'] })
      pushNotification({
        title: '7-day signed buyer link issued',
        detail: 'One-time HMAC link ready for local confirmation.',
        level: 'success',
      })
    },
    onError: (error) => {
      pushNotification({
        title: 'Link issuance failed',
        detail: error instanceof Error ? error.message : 'Could not issue link.',
        level: 'error',
      })
    },
  })

  function setFile(key: keyof UploadFields, file: File | null) {
    setFiles((previous) => ({ ...previous, [key]: file }))
    setUploadError(null)
    if (file) triggerSound('click')
  }

  function handleInvalidFile(message: string) {
    setUploadError(message)
    triggerSound('alert')
  }

  return (
    <main className="main-content supplier-content">
      <div className="page-heading supplier-heading">
        <div>
          <p className="eyebrow">SUPPLIER WORKSPACE / ENCRYPTED INTAKE</p>
          <h1>{invoiceId ? 'Invoice inspection record' : 'Submit an invoice'}</h1>
          <p className="intro">Documents are encrypted locally with AES-256-GCM. Extracted fields are draft data, verified deterministically.</p>
        </div>
        {invoiceId && (
          <Link className="secondary-button" to="/suppliers" onClick={() => triggerSound('click')}>
            ← All invoices
          </Link>
        )}
      </div>

      <section className="synthetic-warning" role="note">
        <span className="warning-mark">!</span>
        <p>
          <strong>Synthetic demo documents only.</strong> Do not upload real personal or company information. Automated checks run deterministic consistency rules; the GSTIN directory is simulated.
        </p>
      </section>

      {invoiceId ? (
        <InvoiceDetails
          query={detailQuery}
          onIssueConfirmation={() => confirmationMutation.mutate(invoiceId)}
          confirmationPath={confirmationPath}
          isIssuing={confirmationMutation.isPending}
          issueError={confirmationMutation.isError ? confirmationMutation.error.message : null}
        />
      ) : (
        <div className="supplier-grid">
          <section className="workspace-card upload-card">
            <div className="section-title">
              <div>
                <p className="eyebrow">NEW SUBMISSION</p>
                <h2>Invoice documents</h2>
              </div>
              <span className="status-tag">AES-256-GCM</span>
            </div>
            <form
              className="upload-form"
              onSubmit={(event) => {
                event.preventDefault()
                uploadMutation.mutate()
              }}
            >
              <FileDrop
                title="Invoice PDF"
                help="Drop the invoice PDF here or click to browse"
                file={files.invoice}
                onChange={(file) => setFile('invoice', file)}
                onInvalid={handleInvalidFile}
                required
              />
              <div className="supporting-label">
                SUPPORTING DOCUMENTS <span>OPTIONAL · STORED ENCRYPTED</span>
              </div>
              <FileDrop
                title="Purchase order"
                help="Optional PO PDF for 3-way match"
                file={files.purchase_order}
                onChange={(file) => setFile('purchase_order', file)}
                onInvalid={handleInvalidFile}
              />
              <FileDrop
                title="Delivery receipt"
                help="Optional receipt PDF for 3-way match"
                file={files.delivery_receipt}
                onChange={(file) => setFile('delivery_receipt', file)}
                onInvalid={handleInvalidFile}
              />
              <p className="upload-hint">PDF only · up to 10 MiB per document · 5 deterministic verification checks run automatically.</p>
              <PipelineLoader
                active={uploadMutation.isPending}
                title="Processing synthetic submission"
                steps={[
                  'Encrypting PDFs with AES-256-GCM',
                  'Extracting text layer / OCR fallback',
                  'Running 3-way & arithmetic checks',
                  'Generating HMAC + MinHash fingerprints',
                ]}
              />
              {uploadError && (
                <div className="form-error" role="alert">
                  {uploadError}
                </div>
              )}
              <button className="primary-button" type="submit" disabled={!files.invoice || uploadMutation.isPending}>
                {uploadMutation.isPending ? 'Encrypting, extracting & checking…' : 'Encrypt & submit invoice'}
              </button>
            </form>
          </section>

          <section className="workspace-card records-card">
            <div className="section-title">
              <div>
                <p className="eyebrow">LOCAL RECORDS</p>
                <h2>Recent submissions</h2>
              </div>
              <span className="count-badge">{listQuery.data?.length ?? 0} records</span>
            </div>
            {listQuery.isPending && <RouteSkeleton rows={4} />}
            {listQuery.isError && <div className="query-state query-error">{listQuery.error.message}</div>}
            {listQuery.data?.length === 0 && <div className="query-state">No invoices submitted yet. Upload a synthetic PDF to begin.</div>}
            {listQuery.data && listQuery.data.length > 0 && (
              <div className="invoice-list">
                {listQuery.data.map((record) => (
                  <Link
                    className="invoice-row"
                    key={record.id}
                    to={`/suppliers/${record.id}`}
                    onClick={() => triggerSound('click')}
                  >
                    <span className="row-document">PDF</span>
                    <span className="row-main">
                      <strong>{record.invoice_number ?? 'Number not extracted'}</strong>
                      <small>
                        {record.supplier_name ?? 'Supplier not extracted'} · {record.invoice_date ?? 'Date unavailable'}
                      </small>
                    </span>
                    <span className="row-amount">{formatMoney(record.currency, record.amount)}</span>
                    <span className={`status-tag status-${record.status.toLowerCase()}`}>{record.status}</span>
                    <span className={`confidence-tag ${record.extraction_confidence}`}>{record.extraction_confidence}</span>
                  </Link>
                ))}
              </div>
            )}
          </section>
        </div>
      )}

      <footer className="page-footer">
        <span>InvoiceShield · Local synthetic prototype</span>
        <span>Uploaded files remain encrypted at rest.</span>
      </footer>
    </main>
  )
}

function InvoiceDetails({
  query,
  onIssueConfirmation,
  confirmationPath,
  isIssuing,
  issueError,
}: {
  query: UseQueryResult<InvoiceDetail, Error>
  onIssueConfirmation: () => void
  confirmationPath: string | null
  isIssuing: boolean
  issueError: string | null
}) {
  const { triggerSound } = useAppExperience()

  if (query.isPending) return <RouteSkeleton rows={4} />
  if (query.isError || !query.data) {
    return <div className="workspace-card query-state query-error">{query.error?.message ?? 'Invoice details unavailable.'}</div>
  }

  const record = query.data
  const extractionErrors = Array.isArray(record.extraction_errors) ? record.extraction_errors : []
  const verificationResults = Array.isArray(record.verification_results) ? record.verification_results : []
  const lineItems = Array.isArray(record.line_items) ? record.line_items : []
  const documents = Array.isArray(record.documents) ? record.documents : []

  return (
    <div className="detail-layout">
      <section className="workspace-card detail-main">
        <div className="section-title detail-title">
          <div>
            <p className="eyebrow">INVOICE SUMMARY</p>
            <h2>{record.invoice_number ?? 'Invoice number not extracted'}</h2>
          </div>
          <span className={`status-tag status-${record.status.toLowerCase()}`}>{record.status}</span>
        </div>

        <div className="detail-fields">
          <DetailField label="Supplier" value={record.supplier_name} />
          <DetailField label="Supplier tax ID · simulated format check" value={record.supplier_tax_id} />
          <DetailField label="Buyer" value={record.buyer_name} />
          <DetailField label="Buyer tax ID · simulated format check" value={record.buyer_tax_id} />
          <DetailField label="Invoice date" value={record.invoice_date} />
          <DetailField label="Extracted total" value={formatMoney(record.currency, record.amount)} />
          <DetailField label="Subtotal · text only" value={record.extraction.subtotal ? `${record.currency} ${record.extraction.subtotal}` : null} />
          <DetailField label="Tax · not verified" value={record.extraction.tax_amount ? `${record.currency} ${record.extraction.tax_amount}` : null} />
        </div>

        <div className="confidence-panel">
          <span className={`confidence-tag ${record.extraction_confidence}`}>{record.extraction_confidence} extraction confidence</span>
          <p>
            {record.extraction_confidence === 'high'
              ? 'Required labeled fields were found in the document layer. This is extraction only, not verification.'
              : 'Some required fields were missing or unreadable. Review the extracted data before any later workflow.'}
          </p>
          {extractionErrors.length > 0 && (
            <ul>
              {extractionErrors.map((error) => (
                <li key={error}>{error}</li>
              ))}
            </ul>
          )}
        </div>

        {record.status === 'VERIFIED' && (
          <section className="inline-action-card">
            <p className="eyebrow">BUYER CONFIRMATION</p>
            <h3>Issue a signed one-time link</h3>
            <p>Link expires in seven days. It is displayed locally; no email is sent.</p>
            <div className="inline-action-row">
              <button className="primary-button" type="button" disabled={isIssuing} onClick={onIssueConfirmation}>
                {isIssuing ? 'Signing…' : 'Issue buyer link'}
              </button>
              {confirmationPath && (
                <Link className="secondary-button" to={confirmationPath} onClick={() => triggerSound('click')}>
                  Open buyer confirmation page →
                </Link>
              )}
            </div>
            {issueError && (
              <p className="finance-feedback finance-error" role="alert">
                {issueError}
              </p>
            )}
          </section>
        )}

        {record.buyer_confirmation && (
          <section className="inline-action-card">
            <p className="eyebrow">BUYER DECISION · {record.buyer_confirmation.state.toUpperCase()}</p>
            {record.risk_assessment && (
              <div className="risk-summary-split">
                <RiskScoreGauge
                  score={record.risk_assessment.trust_score}
                  tier={record.risk_assessment.tier}
                  coverage={record.risk_assessment.coverage}
                  confidenceLabel={record.risk_assessment.confidence_label}
                />
                <div className="risk-summary-details">
                  {record.risk_assessment.dimensions && <RiskDimensionsChart dimensions={record.risk_assessment.dimensions} />}
                  <ul>
                    {record.risk_assessment.reason_codes.map((reason, index) => (
                      <li key={`${index}-${reason}`}>{reason}</li>
                    ))}
                  </ul>
                </div>
              </div>
            )}
            {record.offer && (
              <p className="offer-callout">
                Illustrative terms: <strong>{record.offer.advance_rate}% advance</strong> ({record.currency}{' '}
                {Number(record.offer.advance_amount).toLocaleString('en-IN', { minimumFractionDigits: 2 })}); fee {record.currency}{' '}
                {record.offer.fee}. No real financing is provided.
              </p>
            )}
          </section>
        )}

        <section className="verification-panel" aria-labelledby="verification-heading">
          <div className="verification-heading">
            <div>
              <p className="eyebrow">AUTOMATED VALIDATION</p>
              <h3 id="verification-heading">5 deterministic verification checks</h3>
            </div>
            <span className="verification-disclosure">Deterministic · GSTIN lookup simulated</span>
          </div>
          {verificationResults.length === 0 ? (
            <p className="verification-empty">No verification results are saved for this record.</p>
          ) : (
            <div className="verification-list">
              {verificationResults.map((check) => (
                <article className={`verification-result ${check.outcome}`} key={check.check_name}>
                  <div className="verification-result-heading">
                    <strong>{check.check_name.replace(/_/g, ' ')}</strong>
                    <span className={`verification-outcome ${check.outcome}`}>{check.outcome}</span>
                  </div>
                  <p>{check.evidence.summary}</p>
                  <small>Weight {check.weight} · evidence-based indicator, not a financing decision</small>
                  {check.evidence.notes && check.evidence.notes.length > 0 && (
                    <ul className="verification-notes">
                      {check.evidence.notes.map((note) => (
                        <li key={note}>{note}</li>
                      ))}
                    </ul>
                  )}
                  {check.evidence.comparisons && check.evidence.comparisons.length > 0 && (
                    <details className="verification-evidence">
                      <summary>View comparison evidence</summary>
                      <pre>{JSON.stringify(check.evidence.comparisons, null, 2)}</pre>
                    </details>
                  )}
                </article>
              ))}
            </div>
          )}
        </section>

        {lineItems.length > 0 && (
          <div className="line-items-block">
            <h3>Extracted line items</h3>
            {lineItems.map((item, index) => (
              <div className="line-item" key={`${item.description}-${index}`}>
                <span>{item.description}</span>
                <span>
                  {item.quantity} × {record.currency} {item.unit_price}
                </span>
                <strong>
                  {record.currency} {item.line_total}
                </strong>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="workspace-card stored-documents">
        <div className="vault-banner-img">
          <img src="/media/merkle-vault.jpg" alt="Encrypted vault housing sealed PDF documents" loading="lazy" />
        </div>
        <div className="section-title">
          <div>
            <p className="eyebrow">ENCRYPTED FILES</p>
            <h2>Documents stored</h2>
          </div>
          <span className="count-badge">{documents.length}</span>
        </div>
        <div className="document-list">
          {documents.map((document) => (
            <article className="document-item" key={document.id}>
              <span className="row-document">PDF</span>
              <div className="document-copy">
                <strong>{document.type.replace(/_/g, ' ')}</strong>
                <small>
                  {document.filename} · {(document.size_bytes / 1024).toFixed(1)} KB
                </small>
                <code>SHA-256 {document.sha256.slice(0, 20)}…</code>
              </div>
              <span className="encrypted-chip">Encrypted</span>
            </article>
          ))}
        </div>
        <div className="storage-note">AES-256-GCM at rest with a per-document data key. Keys and paths are never exposed here.</div>
      </section>
    </div>
  )
}

function DetailField({ label, value }: { label: string; value: string | null }) {
  return (
    <div className="detail-field">
      <span>{label}</span>
      <strong>{value ?? 'Not extracted'}</strong>
    </div>
  )
}
