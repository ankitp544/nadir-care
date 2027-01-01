export type Recommendation = 'ADMISSION' | 'DOCTOR_VISIT' | 'HOME_MEDICATION' | 'ROUTINE_FOLLOW_UP'

export type AnalysisResponse = {
  recommendation: Recommendation
  confidence: number
  reasoning: string
  suggested_actions: string[]
  anc_value: number | null
  anc_unit?: string | null
  anc_source?: string | null
  review_required?: boolean
  severity: string
}

const API_BASE = import.meta.env.VITE_API_BASE ?? '/api'

export async function uploadReport(file: File): Promise<AnalysisResponse> {
  const body = new FormData()
  const extension = file.name.split('.').pop()?.toLowerCase()
  const inferredType = extension === 'pdf' ? 'application/pdf'
    : extension === 'png' ? 'image/png' : 'image/jpeg'
  const upload = file.type ? file : new File([file], file.name, { type: inferredType })
  body.append('file', upload)

  let response: Response
  try {
    response = await fetch(`${API_BASE}/upload`, { method: 'POST', body })
  } catch {
    throw new Error('Could not reach the NadirCare server. Check that the backend is running.')
  }

  if (!response.ok) {
    const errorBody = (await response.json().catch(() => null)) as { detail?: unknown } | null
    const detail = errorBody?.detail
    if (typeof detail === 'string') throw new Error(detail)
    if (response.status === 504) {
      throw new Error('Report analysis timed out. Please try again.')
    }
    if (response.status === 502 || response.status === 503) {
      throw new Error('Could not reach the NadirCare server. Check that the backend is running.')
    }
    throw new Error('Upload failed. Please try again.')
  }

  return response.json() as Promise<AnalysisResponse>
}
