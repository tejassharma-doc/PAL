'use client'

/**
 * Settings — redesigned onto AppShell (pal-app.html `S.settings`).
 * Membership (subscription-api), reading prefs (useUiPrefs: text size / high
 * contrast / read-aloud), language (updateProfile), privacy toggles
 * (localStorage), and account (sign out). Data wired to real clients.
 */
import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import { AppShell } from '@/components/layout/AppShell'
import { Icon } from '@/components/ui/Icon'
import { useUiPrefs, TEXT_SCALES } from '@/lib/useUiPrefs'
import { useUiT } from '@/lib/ui-i18n'
import { SUPPORTED_LANGUAGES } from '@/lib/languages'
import { useTranslation } from '@/lib/useTranslation'
import { updateProfile, clearAuth, deleteAccount } from '@/lib/api-auth'
import { prefetchTranslations } from '@/lib/translation-api'
import { markSignedOut } from '@/lib/sessionCookie'
import { getSubscriptionStatus, subscriptionAction, type SubscriptionStatus } from '@/lib/subscription-api'


export default function SettingsPage() {
  const router = useRouter()
  const { lang } = useTranslation()
  const { t } = useUiT()
  const { scale, setScale, hc, setHc } = useUiPrefs()
  const SIZE_T = [t('Standard'), t('Large'), t('Largest')]
  const [sub, setSub] = useState<SubscriptionStatus | null>(null)
  const [subBusy, setSubBusy] = useState(false)
  const [showAllLangs, setShowAllLangs] = useState(false)
  const [signOut, setSignOut] = useState(false)
  const [delAccount, setDelAccount] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [delError, setDelError] = useState<string | null>(null)
  const [phone, setPhone] = useState('')
  const [consentAlways, setConsentAlways] = useState(false)
  const [analytics, setAnalytics] = useState(true)
  const [curLang, setCurLang] = useState('en')

  useEffect(() => {
    if (typeof window === 'undefined') return
    if (!localStorage.getItem('pal_token')) { router.replace('/login'); return }
    setPhone(localStorage.getItem('pal_phone') || '')
    setConsentAlways(localStorage.getItem('pal_consent_always') === '1')
    setAnalytics(localStorage.getItem('pal_usage_analytics') !== '0')
    setCurLang(localStorage.getItem('pal_preferred_lang') || lang || 'en')
    void getSubscriptionStatus().then(setSub)
  }, [router, lang])

  async function act(a: 'pause' | 'resume' | 'cancel') {
    setSubBusy(true)
    try { setSub(await subscriptionAction(a)) }
    catch { /* keep prior */ }
    finally { setSubBusy(false) }
  }

  function chooseLang(code: string) {
    setCurLang(code)
    localStorage.setItem('pal_preferred_lang', code)
    window.dispatchEvent(new Event('storage'))
    void updateProfile({ preferred_language: code }).catch(() => {})
    // Kick off background pre-translation of clinical data for the new language.
    void prefetchTranslations(code)
  }
  function togglePref(key: string, cur: boolean, set: (v: boolean) => void) {
    const v = !cur; set(v); localStorage.setItem(key, v ? '1' : '0')
  }
  function doSignOut() {
    clearAuth(); markSignedOut(); window.location.replace('/')
  }
  async function doDeleteAccount() {
    setDeleting(true); setDelError(null)
    try {
      await deleteAccount()      // clears local auth on success
      markSignedOut()
      window.location.replace('/')
    } catch (e) {
      setDelError(e instanceof Error ? e.message : t('Could not delete your account'))
      setDeleting(false)
    }
  }

  const langs = showAllLangs ? SUPPORTED_LANGUAGES : SUPPORTED_LANGUAGES.slice(0, 8)

  const subState = !sub || !sub.status ? (sub?.active ? 'active' : 'none')
    : sub.status === 'paused' ? 'paused' : sub.status === 'cancelled' ? 'cancelled' : (sub.active ? 'active' : 'none')

  return (
    <AppShell active="settings" title="Settings">
      <div className="page narrow">
        <h1 className="h">{t('Settings')}</h1>

        <h2 className="s">{t('Membership')}</h2>
        <div className="card hl subcard">
          {subState === 'none' ? (
            <>
              <div className="row" style={{ justifyContent: 'space-between' }}><b style={{ fontSize: '1.1em' }}>{t('No active plan')}</b></div>
              <div className="muted">{t('Choose a plan to unlock PAL for you or your family.')}</div>
              <div className="row" style={{ marginTop: '.6em' }}><button className="btn pri" onClick={() => router.push('/pricing')}>{t('Choose a plan')}</button></div>
            </>
          ) : (
            <>
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <b style={{ fontSize: '1.1em' }}>{sub?.plan === 'family' ? t('Family plan') : sub?.plan === 'individual' ? t('Individual plan') : t('PAL membership')}</b>
                {subState === 'active' && <span className="tag ok"><Icon name="check" /> {t('Active')}</span>}
                {subState === 'paused' && <span className="tag warn">{t('Paused')}</span>}
                {subState === 'cancelled' && <span className="tag bad">{t('Cancelled')}</span>}
              </div>
              {sub?.amount_display && <div className="muted">{sub.amount_display}{sub.renews_at ? `. ${t('Renews on')} ${new Date(sub.renews_at).toLocaleDateString()}` : ''}</div>}
              <div className="row" style={{ marginTop: '.6em' }}>
                {subState === 'active' && <>
                  <button className="btn sec" disabled={subBusy} onClick={() => void act('pause')}><Icon name="pause" /> {t('Pause membership')}</button>
                  <button className="btn ghost" style={{ color: 'var(--rose-deep)' }} disabled={subBusy} onClick={() => void act('cancel')}>{t('Cancel membership')}</button>
                </>}
                {subState === 'paused' && <button className="btn pri" disabled={subBusy} onClick={() => void act('resume')}>{t('Resume membership')}</button>}
                {subState === 'cancelled' && <button className="btn pri" onClick={() => router.push('/pricing')}>{t('Renew membership')}</button>}
              </div>
            </>
          )}
        </div>

        <h2 className="s">{t('Reading')}</h2>
        <div className="set">
          <div className="it" style={{ display: 'block' }}>
            <div className="tx"><b>{t('Text size')}</b><span>{t('Makes every screen larger or smaller')}</span></div>
            <div className="sizes" role="group" aria-label="Text size">
              {TEXT_SCALES.map((s, i) => (
                <button key={s} aria-pressed={Math.abs(scale - s) < 0.001} onClick={() => setScale(s)}>
                  <span style={{ fontSize: `${17 * s}px` }}>Aa</span><small>{SIZE_T[i]}</small>
                </button>
              ))}
            </div>
          </div>
          <div className="it"><div className="tx"><b>{t('High contrast')}</b><span>{t('Stronger colours and borders')}</span></div>
            <button className="sw2" role="switch" aria-checked={hc} aria-label="High contrast" onClick={() => setHc(!hc)} /></div>
        </div>

        <h2 className="s">{t('Language')}</h2>
        <div className="langs" role="group" aria-label="Language">
          {langs.map(l => (
            <button key={l.code} aria-pressed={curLang === l.code} onClick={() => chooseLang(l.code)}>
              {l.native}<small>{l.name}</small>
            </button>
          ))}
        </div>
        {!showAllLangs && <button className="btn ghost" style={{ padding: 0 }} onClick={() => setShowAllLangs(true)}>{t('Show all {n} languages').replace('{n}', String(SUPPORTED_LANGUAGES.length))}</button>}

        <h2 className="s">{t('Privacy')}</h2>
        <div className="set">
          <div className="it"><div className="tx"><b>{t('Use my record without asking')}</b><span>{t('Skip the permission question in Ask')}</span></div>
            <button className="sw2" role="switch" aria-checked={consentAlways} aria-label="Use my record without asking" onClick={() => {
              const newVal = !consentAlways
              setConsentAlways(newVal)
              localStorage.setItem('pal_consent_always', newVal ? '1' : '0')
              // Persist to backend so the AI knows whether to use records
              fetch('/api/v2/auth/consent/record', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${localStorage.getItem('pal_token') || ''}` },
                body: JSON.stringify({ consented: newVal }),
              }).catch(() => {})
            }} /></div>
          <div className="it"><div className="tx"><b>{t('Who can see my record')}</b><span>{t('Manage family access and consents')}</span></div>
            <button className="iconbtn" aria-label="Manage access" onClick={() => router.push('/family')}><Icon name="right" /></button></div>
          <div className="it"><div className="tx"><b>{t('Help improve PAL')}</b><span>{t('Share anonymous usage data')}</span></div>
            <button className="sw2" role="switch" aria-checked={analytics} aria-label="Share usage data" onClick={() => togglePref('pal_usage_analytics', analytics, setAnalytics)} /></div>
          <div className="it"><div className="tx"><b>{t('Download my data')}</b><span>{t('A copy of everything PAL holds — medications, visits, records and more.')}</span></div>
            <div className="row" style={{ gap: '.4em' }}>
              <button className="btn sec" style={{ padding: '0 .8em', minHeight: '2.4em', fontSize: '.85em' }}
                onClick={() => {
                  const token = localStorage.getItem('pal_token') || ''
                  fetch('/api/user/data-export?format=json', { headers: { Authorization: `Bearer ${token}` } })
                    .then(r => r.blob()).then(blob => {
                      const a = document.createElement('a'); a.href = URL.createObjectURL(blob)
                      a.download = 'pal-data.json'; a.click()
                    })
                }}>JSON</button>
              <button className="btn sec" style={{ padding: '0 .8em', minHeight: '2.4em', fontSize: '.85em' }}
                onClick={() => {
                  const token = localStorage.getItem('pal_token') || ''
                  fetch('/api/user/data-export?format=xml', { headers: { Authorization: `Bearer ${token}` } })
                    .then(r => r.blob()).then(blob => {
                      const a = document.createElement('a'); a.href = URL.createObjectURL(blob)
                      a.download = 'pal-data.xml'; a.click()
                    })
                }}>XML</button>
            </div></div>
          <div className="it" style={{ display: 'block' }}>
            <div className="tx"><b style={{ color: 'var(--rose-deep)' }}>{t('Delete account')}</b><span>{t('Permanently removes your account and all your data. This cannot be undone.')}</span></div>
            <button className="btn danger" style={{ marginTop: '.6em' }} onClick={() => { setDelError(null); setDelAccount(true) }}>{t('Delete account')}</button>
          </div>
        </div>

        <h2 className="s">{t('Account')}</h2>
        <div className="set">
          <div className="it"><div className="tx"><b>{t('Profile and emergency contact')}</b><span>{t('Name, photo, blood group, ABHA ID')}</span></div>
            <button className="iconbtn" aria-label="Open profile" onClick={() => router.push('/profile')}><Icon name="right" /></button></div>
          {phone && <div className="it"><div className="tx"><b>{t('Mobile number')}</b><span>{phone}</span></div></div>}
          <div className="it"><button className="btn sec" style={{ color: 'var(--rose-deep)' }} onClick={() => setSignOut(true)}>{t('Sign out')}</button></div>
        </div>
      </div>

      <div className={`overlay${signOut ? ' on' : ''}`} role="dialog" aria-modal="true" aria-label="Sign out" onClick={e => { if (e.target === e.currentTarget) setSignOut(false) }}>
        <div className="sheet">
          <h3>{t('Sign out of PAL?')}</h3>
          <p className="muted" style={{ marginTop: '.3em' }}>{t('You can sign back in any time with your mobile number.')}</p>
          <div className="stack2">
            <button className="btn danger" onClick={doSignOut}>{t('Sign out')}</button>
            <button className="btn sec" onClick={() => setSignOut(false)}>{t('Stay signed in')}</button>
          </div>
        </div>
      </div>

      <div className={`overlay${delAccount ? ' on' : ''}`} role="dialog" aria-modal="true" aria-label="Delete account" onClick={e => { if (e.target === e.currentTarget && !deleting) setDelAccount(false) }}>
        <div className="sheet">
          <h3>{t('Delete your account?')}</h3>
          <p className="muted" style={{ marginTop: '.3em' }}>{t('This permanently deletes your profile, records, medicines, visits, conversations and everything else in your account.')} <b>{t('This cannot be undone.')}</b></p>
          {delError && <p className="small" style={{ color: 'var(--rose-deep)', marginTop: '.4em' }}>{delError}</p>}
          <div className="stack2">
            <button className="btn danger" disabled={deleting} onClick={() => void doDeleteAccount()}>{deleting ? t('Deleting…') : t('Delete my account')}</button>
            <button className="btn sec" disabled={deleting} onClick={() => setDelAccount(false)}>{t('Keep my account')}</button>
          </div>
        </div>
      </div>
    </AppShell>
  )
}
