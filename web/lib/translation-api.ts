/**
 * PAL Regional Language Translation API client.
 *
 * Wraps GET /translations/* endpoints that return clinical data
 * (medications, nutrition, prescriptions, consultations, lab results)
 * translated into the user's preferred regional language.
 *
 * Usage:
 *   const { medications } = await getTranslatedMedications(patientId, lang)
 *
 * When lang is 'en' or unset the original English data is returned unchanged
 * (the backend short-circuits without calling Sarvam).
 */

function authHeaders(): Record<string, string> {
  if (typeof window === 'undefined') return {}
  const token = localStorage.getItem('pal_token')
  return token ? { Authorization: `Bearer ${token}` } : {}
}

function patientId(): string | null {
  if (typeof window === 'undefined') return null
  return localStorage.getItem('pal_patient_id')
}

/** Current language from localStorage, e.g. 'hi', 'ta', 'en'. */
export function currentLang(): string {
  if (typeof window === 'undefined') return 'en'
  return localStorage.getItem('pal_preferred_lang') || 'en'
}

/** True when no translation is needed (English or unset). */
export function needsTranslation(lang?: string): boolean {
  const l = lang ?? currentLang()
  return !!l && l !== 'en' && !l.startsWith('en-')
}

async function get<T>(path: string, params?: Record<string, string>): Promise<T> {
  const url = new URL(`/api${path}`, typeof window !== 'undefined' ? window.location.origin : 'http://localhost')
  if (params) Object.entries(params).forEach(([k, v]) => url.searchParams.set(k, v))
  const res = await fetch(url.pathname + url.search, { headers: authHeaders() })
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
  return res.json() as Promise<T>
}

// ── Medications ───────────────────────────────────────────────────────────────

export interface TranslatedMedication {
  id: string
  medicine_name: string | null
  dosage: string | null
  frequency_label: string | null
  food_timing_label: string | null
  instructions: string | null
  notes: string | null
  is_active: boolean | null
  start_date: string | null
  end_date: string | null
}

export async function getTranslatedMedications(
  pid?: string,
  lang?: string,
): Promise<{ medications: TranslatedMedication[]; language: string }> {
  const id = pid || patientId()
  if (!id) return { medications: [], language: 'en' }
  const l = lang ?? currentLang()
  return get('/translations/medications', { patient_id: id, lang: l })
}

// ── Nutrition ─────────────────────────────────────────────────────────────────

export interface TranslatedNutritionItem {
  id: number
  day_number: number | null
  day_label: string | null
  feed_time: string | null
  recipe_name: string | null
  servings: number | null
  energy_kcal: number | null
  protein_g: number | null
  carb_g: number | null
  fat_g: number | null
  instructions: string | null
}

export async function getTranslatedNutrition(
  pid?: string,
  lang?: string,
): Promise<{ has_plan: boolean; prescription_id?: string; items?: TranslatedNutritionItem[]; language: string }> {
  const id = pid || patientId()
  if (!id) return { has_plan: false, language: 'en' }
  const l = lang ?? currentLang()
  return get('/translations/nutrition', { patient_id: id, lang: l })
}

// ── Prescriptions ─────────────────────────────────────────────────────────────

export interface TranslatedPrescription {
  id: string
  diagnosis: string | null
  notes: string | null
  follow_up_instructions: string | null
  chief_complaint: string | null
  created_at: string | null
}

export async function getTranslatedPrescriptions(
  pid?: string,
  lang?: string,
): Promise<{ prescriptions: TranslatedPrescription[]; language: string }> {
  const id = pid || patientId()
  if (!id) return { prescriptions: [], language: 'en' }
  const l = lang ?? currentLang()
  return get('/translations/prescriptions', { patient_id: id, lang: l })
}

// ── Consultations ─────────────────────────────────────────────────────────────

export interface TranslatedConsultation {
  id: string
  chief_complaint: string | null
  diagnosis: string | null
  treatment_plan: string | null
  examination_findings: string | null
  patient_summary: string | null
  created_at: string | null
}

export async function getTranslatedConsultations(
  pid?: string,
  lang?: string,
): Promise<{ consultations: TranslatedConsultation[]; language: string }> {
  const id = pid || patientId()
  if (!id) return { consultations: [], language: 'en' }
  const l = lang ?? currentLang()
  return get('/translations/consultations', { patient_id: id, lang: l })
}

// ── Lab results ───────────────────────────────────────────────────────────────

export interface TranslatedLabResult {
  id: string
  report_name: string | null
  report_type: string | null
  remarks: string | null
  display_name: string | null
  analyte: string | null
  result: string | null
  numeric_value: number | null
  unit: string | null
  flag: string | null
  collected_at: string | null
}

export async function getTranslatedLabResults(
  pid?: string,
  lang?: string,
): Promise<{ lab_results: TranslatedLabResult[]; language: string }> {
  const id = pid || patientId()
  if (!id) return { lab_results: [], language: 'en' }
  const l = lang ?? currentLang()
  return get('/translations/lab-results', { patient_id: id, lang: l })
}

// ── One-off snippet translation ───────────────────────────────────────────────

export async function translateSnippet(
  text: string,
  targetLanguage: string,
): Promise<string> {
  if (!text || !needsTranslation(targetLanguage)) return text
  try {
    const res = await fetch('/api/translations/translate', {
      method: 'POST',
      headers: { ...authHeaders(), 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, target_language: targetLanguage }),
    })
    if (!res.ok) return text
    const j = await res.json()
    return j.translated || text
  } catch {
    return text
  }
}

// ── Prefetch (background) ─────────────────────────────────────────────────────

/**
 * Ask the backend to pre-translate clinical data for the current patient + language.
 * Fire-and-forget — the backend translates in the background; subsequent data
 * requests will find the cache populated.
 */
export async function prefetchTranslations(
  lang: string,
  pid?: string,
  tables: string[] = ['medications', 'nutrition', 'prescriptions'],
): Promise<void> {
  const id = pid || patientId()
  if (!id || !needsTranslation(lang)) return
  try {
    await fetch('/api/translations/prefetch', {
      method: 'POST',
      headers: { ...authHeaders(), 'Content-Type': 'application/json' },
      body: JSON.stringify({ patient_id: id, lang, tables }),
    })
  } catch { /* fire-and-forget */ }
}
