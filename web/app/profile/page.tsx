'use client'

/**
 * Profile — view + inline edit on the same page.
 * Clicking "Edit profile" flips to an editable form in place (no navigation).
 * Saving PATCHes /api/user/profile and returns to the view.
 */
import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import { AppShell } from '@/components/layout/AppShell'
import { Icon } from '@/components/ui/Icon'
import { getUserProfile, updatePatientProfile } from '@/lib/api-auth'
import { useUiT } from '@/lib/ui-i18n'

type Patient = NonNullable<Awaited<ReturnType<typeof getUserProfile>>['patient']>

function fmtDate(iso?: string): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

type Form = {
  full_name: string; date_of_birth: string; gender: string; blood_group: string
  address: string; email: string; allergies: string; chronic_conditions: string
  current_medications: string; abha_id: string; abha_address: string
  ec_name: string; ec_relationship: string; ec_phone: string
}

function patientToForm(p: Patient): Form {
  const ec = p.emergency_contact as Record<string, string> | null | undefined
  return {
    full_name: p.full_name || '',
    date_of_birth: p.date_of_birth ? p.date_of_birth.slice(0, 10) : '',
    gender: p.gender || '',
    blood_group: p.blood_group || '',
    address: p.address || '',
    email: p.email || '',
    allergies: p.allergies || '',
    chronic_conditions: p.chronic_conditions || '',
    current_medications: p.current_medications || '',
    abha_id: p.abha_id || '',
    abha_address: p.abha_address || '',
    ec_name: ec?.name || '',
    ec_relationship: ec?.relationship || '',
    ec_phone: ec?.phone || '',
  }
}

export default function ProfilePage() {
  const router = useRouter()
  const { t } = useUiT()
  const [patient, setPatient] = useState<Patient | null>(null)
  const [loading, setLoading] = useState(true)
  const [editing, setEditing] = useState(false)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [form, setForm] = useState<Form | null>(null)

  useEffect(() => {
    if (typeof window === 'undefined') return
    if (!localStorage.getItem('pal_token')) { router.replace('/login'); return }
    ;(async () => {
      try {
        const data = await getUserProfile()
        setPatient(data.patient)
        if (data.patient) setForm(patientToForm(data.patient))
      } catch { /* ignore */ }
      finally { setLoading(false) }
    })()
  }, [router])

  function startEdit() { if (patient) { setForm(patientToForm(patient)); setSaveError('') } setEditing(true) }
  function cancelEdit() { setEditing(false); setSaveError('') }

  async function save() {
    if (!form) return
    setSaving(true); setSaveError('')
    try {
      const payload = {
        full_name: form.full_name,
        date_of_birth: form.date_of_birth || undefined,
        gender: form.gender || undefined,
        blood_group: form.blood_group || undefined,
        address: form.address || undefined,
        email: form.email || undefined,
        allergies: form.allergies || undefined,
        chronic_conditions: form.chronic_conditions || undefined,
        current_medications: form.current_medications || undefined,
        abha_id: form.abha_id || undefined,
        abha_address: form.abha_address || undefined,
        emergency_contact: (form.ec_name || form.ec_phone) ? {
          name: form.ec_name, relationship: form.ec_relationship, phone: form.ec_phone,
        } : undefined,
      }
      await updatePatientProfile(payload)
      // Reload fresh data from server.
      const fresh = await getUserProfile()
      setPatient(fresh.patient)
      if (fresh.patient) setForm(patientToForm(fresh.patient))
      setEditing(false)
    } catch (e) {
      setSaveError(e instanceof Error ? e.message : 'Could not save. Please try again.')
    } finally { setSaving(false) }
  }

  const p = patient
  const initial = (p?.full_name || 'Y').trim().charAt(0).toUpperCase()

  const set = (k: keyof Form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setForm(f => f ? { ...f, [k]: e.target.value } : f)

  return (
    <AppShell active="settings" title={t('Profile')}>
      <div className="page narrow">

        {/* Header */}
        <div className="headrow">
          <div className="row" style={{ gap: '1em' }}>
            <span className="av a" style={{ width: '4.2em', height: '4.2em', fontSize: '1.3em', borderRadius: '1.1em' }}>{initial}</span>
            <div>
              <h1 className="h">{p?.full_name || t('Your profile')}</h1>
              <p className="lede">{p?.phone || ''}</p>
            </div>
          </div>
          {!editing
            ? <button className="btn sec" onClick={startEdit}>{t('Edit profile')}</button>
            : <div className="row" style={{ gap: '.5em' }}>
                <button className="btn ghost" onClick={cancelEdit} disabled={saving}>{t('Cancel')}</button>
                <button className="btn pri" onClick={save} disabled={saving}>
                  {saving ? t('Saving…') : t('Save')}
                </button>
              </div>
          }
        </div>

        {saveError && (
          <div className="alertcard" style={{ marginTop: '.8em' }}>
            <Icon name="alert" /><span className="muted small">{saveError}</span>
          </div>
        )}

        {loading ? <div className="muted" style={{ marginTop: '1em' }}>{t('Loading…')}</div> : (
          <>
            {/* ── View mode ──────────────────────────────────────────── */}
            {!editing && (<>
              <h2 className="s"><Icon name="user" /> {t('About you')}</h2>
              <div className="card kv">
                <div><span>{t('Date of birth')}</span><b>{fmtDate(p?.date_of_birth)}</b></div>
                <div><span>{t('Gender')}</span><b>{p?.gender || '—'}</b></div>
                <div><span>{t('Address')}</span><b>{p?.address || '—'}</b></div>
                <div><span>{t('Email')}</span><b>{p?.email || '—'}</b></div>
              </div>

              <h2 className="s"><Icon name="idc" /> {t('Health IDs')}</h2>
              <div className="card kv">
                <div><span>{t('ABHA number')}</span><b>{p?.abha_id || '—'}</b></div>
                <div><span>{t('ABHA address')}</span><b>{p?.abha_address || '—'}</b></div>
                <div><span>{t('Medical record number')}</span><b>{p?.mrn || '—'}</b></div>
              </div>

              <h2 className="s"><Icon name="drop" /> {t('Medical details')}</h2>
              <div className="card kv">
                <div><span>{t('Blood group')}</span><b>{p?.blood_group || '—'}</b></div>
                <div><span>{t('Allergies')}</span><b>{p?.allergies || t('None recorded')}</b></div>
                <div><span>{t('Long-term conditions')}</span><b>{p?.chronic_conditions || t('None recorded')}</b></div>
                <div><span>{t('Current medicines')}</span><b>{p?.current_medications || t('None recorded')}</b></div>
              </div>

              <h2 className="s"><Icon name="phone" /> {t('Emergency contact')}</h2>
              <div className="card row" style={{ justifyContent: 'space-between' }}>
                {(() => { const ec = p?.emergency_contact as Record<string, string> | null | undefined; return (<>
                  <div><b>{ec?.name || t('Not set')}</b><div className="muted small">{[ec?.relationship, ec?.phone].filter(Boolean).join(', ') || t('Add one in your record')}</div></div>
                  {ec?.phone && <a className="btn pri" href={`tel:${ec.phone}`}><Icon name="phone" /> {t('Call')}</a>}
                </>)})()}
              </div>
            </>)}

            {/* ── Edit mode — inline form ─────────────────────────── */}
            {editing && form && (<>
              <h2 className="s"><Icon name="user" /> {t('About you')}</h2>
              <div className="card" style={{ display: 'grid', gap: '.8em' }}>
                <label className="field">
                  <span>{t('Full name')}</span>
                  <input className="" value={form.full_name} onChange={set('full_name')} placeholder={t('Full name')} />
                </label>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '.8em' }}>
                  <label className="field">
                    <span>{t('Date of birth')}</span>
                    <input className="" type="date" value={form.date_of_birth} onChange={set('date_of_birth')} />
                  </label>
                  <label className="field">
                    <span>{t('Gender')}</span>
                    <select className="" value={form.gender} onChange={set('gender')}>
                      <option value="">{t('Select…')}</option>
                      <option value="male">{t('Male')}</option>
                      <option value="female">{t('Female')}</option>
                      <option value="other">{t('Other')}</option>
                    </select>
                  </label>
                </div>
                <label className="field">
                  <span>{t('Address')}</span>
                  <input className="" value={form.address} onChange={set('address')} placeholder={t('City / area')} />
                </label>
                <label className="field">
                  <span>{t('Email')}</span>
                  <input className="" type="email" value={form.email} onChange={set('email')} placeholder="email@example.com" />
                </label>
              </div>

              <h2 className="s"><Icon name="idc" /> {t('Health IDs')} <span className="muted small" style={{ fontWeight: 400 }}>({t('Optional')})</span></h2>
              <div className="card" style={{ display: 'grid', gap: '.8em' }}>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '.8em' }}>
                  <label className="field"><span>{t('ABHA number')}</span><input className="" value={form.abha_id} onChange={set('abha_id')} placeholder="—" /></label>
                  <label className="field"><span>{t('ABHA address')}</span><input className="" value={form.abha_address} onChange={set('abha_address')} placeholder="—" /></label>
                </div>
              </div>

              <h2 className="s"><Icon name="drop" /> {t('Medical details')}</h2>
              <div className="card" style={{ display: 'grid', gap: '.8em' }}>
                <label className="field">
                  <span>{t('Blood group')}</span>
                  <select className="" value={form.blood_group} onChange={set('blood_group')}>
                    <option value="">{t('Select…')}</option>
                    {['A+','A-','B+','B-','AB+','AB-','O+','O-'].map(bg => <option key={bg} value={bg}>{bg}</option>)}
                  </select>
                </label>
                <label className="field">
                  <span>{t('Allergies')}</span>
                  <input className="" value={form.allergies} onChange={set('allergies')} placeholder="NA" />
                </label>
                <label className="field">
                  <span>{t('Long-term conditions')}</span>
                  <input className="" value={form.chronic_conditions} onChange={set('chronic_conditions')} placeholder="NA" />
                </label>
                <label className="field">
                  <span>{t('Current medicines')}</span>
                  <input className="" value={form.current_medications} onChange={set('current_medications')} placeholder="NA" />
                </label>
              </div>

              <h2 className="s"><Icon name="phone" /> {t('Emergency contact')}</h2>
              <div className="card" style={{ display: 'grid', gap: '.8em' }}>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '.8em' }}>
                  <label className="field"><span>{t('Name')}</span><input className="" value={form.ec_name} onChange={set('ec_name')} placeholder={t('Contact name')} /></label>
                  <label className="field"><span>{t('Relationship')}</span><input className="" value={form.ec_relationship} onChange={set('ec_relationship')} placeholder={t('e.g. Spouse')} /></label>
                </div>
                <label className="field"><span>{t('Phone')}</span><input className="" type="tel" value={form.ec_phone} onChange={set('ec_phone')} placeholder="10-digit mobile" /></label>
              </div>

              <div className="row" style={{ marginTop: '1em', justifyContent: 'flex-end', gap: '.6em' }}>
                <button className="btn ghost" onClick={cancelEdit} disabled={saving}>{t('Cancel')}</button>
                <button className="btn pri" onClick={save} disabled={saving}>
                  {saving ? t('Saving…') : t('Save changes')}
                </button>
              </div>
            </>)}
          </>
        )}
      </div>
    </AppShell>
  )
}
