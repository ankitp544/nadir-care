import { useEffect, useId, useState } from 'react'
import { uploadReport, type AnalysisResponse, type Recommendation } from './api'
import './App.css'

const MAX_FILE_BYTES = 10 * 1024 * 1024

function isSupportedReport(file: File) {
  const type = file.type.toLowerCase()
  if (type) return ['image/jpeg', 'image/jpg', 'image/png', 'application/pdf'].includes(type)
  return /\.(jpg|jpeg|png|pdf)$/i.test(file.name)
}

function formatAnc(value: number) {
  return Number.isInteger(value) ? String(value) : value.toLocaleString(undefined, { maximumFractionDigits: 1 })
}

export default function App() {
  const fileInputId = useId()
  const [file, setFile] = useState<File | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [status, setStatus] = useState<'idle' | 'analyzing'>('idle')
  const [result, setResult] = useState<AnalysisResponse | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!file || file.type === 'application/pdf' || /\.pdf$/i.test(file.name)) {
      setPreviewUrl(null)
      return
    }
    const url = URL.createObjectURL(file)
    setPreviewUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [file])

  function chooseFile(next: File | undefined) {
    setResult(null)
    setError(null)
    if (!next) {
      setFile(null)
      return
    }
    if (!isSupportedReport(next)) {
      setFile(null)
      setError('Please upload a JPG, PNG, or PDF blood count report.')
      return
    }
    if (next.size > MAX_FILE_BYTES) {
      setFile(null)
      setError('That file is larger than 10 MB. Choose a smaller file.')
      return
    }
    setFile(next)
  }

  async function analyze() {
    if (!file) {
      setError('Please select a file first.')
      return
    }
    setStatus('analyzing')
    setError(null)
    setResult(null)
    try {
      setResult(await uploadReport(file))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed. Please try again.')
    } finally {
      setStatus('idle')
    }
  }

  const analyzing = status === 'analyzing'

  return (
    <main className="page">
      <header className="header">
        <p className="eyebrow">Blood count report</p>
        <h1>NadirCare</h1>
        <p className="lede">
          Upload a CBC image or PDF. NadirCare reads the absolute neutrophil count and suggests a next step.
        </p>
      </header>

      <section className="card" aria-labelledby="upload-heading">
        <h2 id="upload-heading">Select your blood count report</h2>
        <p className="file-name">{file ? file.name : 'No file selected'}</p>

        {previewUrl && (
          <img className="preview" src={previewUrl} alt="Selected blood count report" />
        )}

        <label className="file-button" htmlFor={fileInputId}>
          Select report
          <input
            id={fileInputId}
            type="file"
            accept="image/jpeg,image/png,application/pdf,.jpg,.jpeg,.png,.pdf"
            disabled={analyzing}
            onChange={(event) => {
              chooseFile(event.target.files?.[0])
              event.target.value = ''
            }}
          />
        </label>
      </section>

      <button className="upload" type="button" disabled={!file || analyzing} onClick={analyze}>
        {analyzing ? 'Analyzing…' : 'Upload report'}
      </button>

      {analyzing && (
        <p className="status" role="status">
          Analyzing your report…
        </p>
      )}

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {result && <Result result={result} />}

      <p className="disclaimer">
        This is decision support from a rule-based reading of the report. A clinician makes the care decision.
      </p>
    </main>
  )
}

const CARE: Record<Recommendation, { title: string; tone: string; subtitle: string; icon: 'hospital' | 'calendar' | 'home' }> = {
  ADMISSION: { title: 'Hospital admission', tone: 'urgent', subtitle: 'Urgent care recommended', icon: 'hospital' },
  DOCTOR_VISIT: { title: 'See a doctor', tone: 'consult', subtitle: 'Professional review recommended', icon: 'calendar' },
  HOME_MEDICATION: { title: 'Home care', tone: 'home', subtitle: 'Home care recommended', icon: 'home' },
  ROUTINE_FOLLOW_UP: { title: 'Routine follow-up', tone: 'home', subtitle: 'ANC does not indicate neutropenia by the common adult threshold', icon: 'calendar' },
}

function CareIcon({ name }: { name: 'hospital' | 'calendar' | 'home' | 'file' }) {
  const paths = {
    hospital: <><path d="M4 21V5h16v16M2 21h20M9 21v-5h6v5" /><path d="M12 7v6M9 10h6" /></>,
    calendar: <><rect x="3" y="5" width="18" height="16" rx="3" /><path d="M7 3v4m10-4v4M3 10h18m-12 5 2 2 4-4" /></>,
    home: <><path d="m3 11 9-8 9 8M5 10v11h14V10M9 21v-7h6v7" /></>,
    file: <><path d="M6 3h8l5 5v13H6zM14 3v6h5M9 13h7m-7 4h7" /></>,
  }
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>
}

function Result({ result }: { result: AnalysisResponse }) {
  const care = Object.hasOwn(CARE, result.recommendation) ? CARE[result.recommendation] : null
  const confidence = Number.isFinite(result.confidence) && result.confidence >= 0 && result.confidence <= 1
    ? Math.round(result.confidence * 100) : null
  return (
    <section className={'card result ' + (care?.tone ?? 'unknown')} aria-labelledby="result-heading" aria-live="polite">
      <div className="result-banner">
        <span className="care-icon"><CareIcon name={care?.icon ?? 'file'} /></span>
        <div>
          <p className="result-kicker">Care recommendation</p>
          <h2 id="result-heading">{care?.title ?? 'Recommendation unavailable'}</h2>
          <p className="banner-subtitle">{care?.subtitle ?? 'Please review the report with a clinician.'}</p>
        </div>
      </div>
      <div className="result-body">
        <dl className="meta">
          <div><dt>Severity</dt><dd>{result.severity || 'Not provided'}</dd></div>
          {result.anc_value != null && Number.isFinite(result.anc_value) && (
            <div><dt>{result.anc_source === 'vision_calculated' ? 'Vision-calculated ANC' : result.anc_source === 'vision_reported' ? 'Vision-read ANC' : result.anc_source === 'calculated' ? 'Calculated ANC' : 'ANC'}</dt><dd>{formatAnc(result.anc_value)} <span>{result.anc_unit ?? 'cells/µL'}</span></dd></div>
          )}
          {!result.review_required && confidence !== null && <div><dt>Rule confidence</dt><dd>{confidence}%</dd></div>}
        </dl>
        {result.reasoning && <section className="detail-section">
          <h3>Why this recommendation</h3>
          <p>{result.reasoning}</p>
        </section>}
        {Array.isArray(result.suggested_actions) && result.suggested_actions.length > 0 && (
          <section className="detail-section">
            <h3>Suggested next steps</h3>
            <ul className="actions">
              {result.suggested_actions.map((action, index) => <li key={index}><span className="action-number" aria-hidden="true">{index + 1}</span><span>{action}</span></li>)}
            </ul>
          </section>
        )}
        <p className="result-note">{result.review_required ? 'Vision extraction may misread numbers or units. Verify the values against the original report with a clinician. ANC alone cannot determine care or medication needs.' : 'This recommendation is based on report rules. Confirm care and medication decisions with a clinician.'}</p>
      </div>
    </section>
  )
}
