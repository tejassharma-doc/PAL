'use client'

/**
 * Ask — redesigned onto AppShell (pal-app.html `S.ask`), powered by the
 * patient-scoped Hermes chat agent (Gemma-4 + knowledge retrieval + tools),
 * streamed token-by-token. The older /api/search stack needs a provisioned
 * Tenant row (hence "Tenant not found" on this deployment), so Ask uses the
 * Hermes path instead. Threads from listConversations, SOS card, deep-link ?q=.
 */
import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { AppShell } from '@/components/layout/AppShell'
import { Icon } from '@/components/ui/Icon'
import { PalVoice } from '@/components/PalEmblem'
import Markdown, { CopyAnswerButton } from '@/components/Markdown'
import { askHermes, askHermesStream, askHermesVoice } from '@/lib/hermes-api'
import { listConversations, getConversationTurns, type ConversationSummary } from '@/lib/api'
import { takePendingVoice } from '@/lib/pending-voice'
import { useUiT } from '@/lib/ui-i18n'

type Msg = { id: string; role: 'user' | 'assistant'; text: string; thinking?: boolean; secondLook?: boolean; error?: boolean }

const SOS_WORDS = ['chest pain', "can't breathe", 'cant breathe', 'stroke', 'suicid', 'bleeding heavily', 'unconscious', 'heart attack']

function AskInner() {
  const router = useRouter()
  const sp = useSearchParams()
  const { t } = useUiT()
  const [msgs, setMsgs] = useState<Msg[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [threads, setThreads] = useState<ConversationSummary[]>([])
  const [sos, setSos] = useState<string | null>(null)
  const [noPatient, setNoPatient] = useState(false)

  const [recording, setRecording] = useState(false)
  // Consent: null = not yet decided, true = consented, false = declined.
  // 'skip' = pal_consent_always is on so we never ask.
  const [consentState, setConsentState] = useState<'pending' | 'granted' | 'declined' | 'skip'>('skip')
  const [pendingQuery, setPendingQuery] = useState<string | null>(null)
  const conversationId = useRef<string | undefined>(undefined)
  const endRef = useRef<HTMLDivElement>(null)
  const started = useRef(false)
  const mediaRef = useRef<MediaRecorder | null>(null)
  const chunksRef = useRef<Blob[]>([])

  useEffect(() => {
    if (typeof window === 'undefined') return
    if (!localStorage.getItem('pal_token')) { router.replace('/login'); return }
    if (!localStorage.getItem('pal_patient_id')) { setNoPatient(true); return }
    // Check consent: if user pre-approved in Settings, skip the prompt.
    const always = localStorage.getItem('pal_consent_always') === '1'
    setConsentState(always ? 'skip' : 'pending')
    void listConversations().then(setThreads).catch(() => {})
    const q = sp?.get('q')
    if (q && !started.current) { started.current = true; void ask(q) }
    // A voice clip recorded on the Home search box, handed off for transcription.
    if (sp?.get('voice') === '1' && !started.current) {
      const blob = takePendingVoice()
      if (blob) { started.current = true; void sendVoice(blob) }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [router])

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [msgs])

  const run = useCallback(async (q: string, second: boolean) => {
    const patientId = localStorage.getItem('pal_patient_id') || ''
    setBusy(true)
    const id = Date.now().toString()
    setMsgs(p => [
      ...p,
      ...(second ? [] : [{ id: `u-${id}`, role: 'user', text: q } as Msg]),
      { id: `a-${id}`, role: 'assistant', text: '', thinking: true, secondLook: second },
    ])
    const prompt = second ? `Please re-check and reconsider your previous answer carefully, then answer again: ${q}` : q
    let acc = ''
    try {
      await askHermesStream(
        prompt, patientId, conversationId.current,
        (delta) => { acc += delta; setMsgs(p => p.map(m => m.id === `a-${id}` ? { ...m, text: acc, thinking: false } : m)) },
        (cid) => { if (cid) conversationId.current = cid },
      )
      if (!acc) {
        // Stream yielded nothing (or the /stream route isn't deployed) — fall back to the plain endpoint.
        const r = await askHermes(prompt, patientId, conversationId.current)
        conversationId.current = r.conversation_id || conversationId.current
        acc = r.answer || 'No answer was returned. Please try rephrasing.'
        setMsgs(p => p.map(m => m.id === `a-${id}` ? { ...m, thinking: false, text: acc } : m))
      }
    } catch (streamErr) {
      // Streaming failed outright (e.g. older backend without /chat/stream) — try non-streaming.
      try {
        const r = await askHermes(prompt, patientId, conversationId.current)
        conversationId.current = r.conversation_id || conversationId.current
        setMsgs(p => p.map(m => m.id === `a-${id}` ? { ...m, thinking: false, text: r.answer || 'No answer was returned.' } : m))
      } catch (e) {
        const msg = e instanceof Error ? e.message : (streamErr instanceof Error ? streamErr.message : 'Could not reach the server.')
        setMsgs(p => p.map(m => m.id === `a-${id}` ? { ...m, thinking: false, error: true, text: `⚠ ${msg}` } : m))
      }
    } finally { setBusy(false) }
  }, [])

  async function ask(raw: string) {
    const q = raw.trim()
    if (!q || busy) return
    setInput('')
    if (SOS_WORDS.some(w => q.toLowerCase().includes(w))) { setSos(q); return }
    // If consent not yet decided, hold the query and show the consent prompt.
    if (consentState === 'pending') {
      setPendingQuery(q)
      return
    }
    await run(q, false)
  }

  async function grantConsent(consented: boolean) {
    // Save to localStorage and backend.
    localStorage.setItem('pal_consent_always', consented ? '1' : '0')
    setConsentState(consented ? 'granted' : 'declined')
    const token = localStorage.getItem('pal_token') || ''
    fetch('/api/v2/auth/consent/record', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ consented }),
    }).catch(() => {})
    // Run the held query if user allowed.
    if (consented && pendingQuery) {
      const q = pendingQuery
      setPendingQuery(null)
      await run(q, false)
    } else {
      setPendingQuery(null)
    }
  }

  // ── Voice Ask: record → Sarvam STT → Gemma (English) → answer in your language ──
  async function sendVoice(blob: Blob) {
    const patientId = localStorage.getItem('pal_patient_id') || ''
    setBusy(true)
    const id = Date.now().toString()
    setMsgs(p => [
      ...p,
      { id: `u-${id}`, role: 'user', text: `🎤 ${t('Transcribing…')}` },
      { id: `a-${id}`, role: 'assistant', text: '', thinking: true },
    ])
    try {
      const ext = blob.type.includes('ogg') ? 'ogg' : blob.type.includes('wav') ? 'wav' : blob.type.includes('mp4') ? 'mp4' : 'webm'
      const r = await askHermesVoice(blob, patientId, conversationId.current, `query.${ext}`)
      conversationId.current = r.conversation_id || conversationId.current
      setMsgs(p => p.map(m =>
        m.id === `u-${id}` ? { ...m, text: r.transcript || '🎤' }
          : m.id === `a-${id}` ? { ...m, thinking: false, text: r.answer || 'No answer was returned.' }
            : m))
    } catch (e) {
      const msg = e instanceof Error ? e.message : 'Could not process the recording.'
      setMsgs(p => p.map(m =>
        m.id === `u-${id}` ? { ...m, text: `🎤 ${t('Voice message')}` }
          : m.id === `a-${id}` ? { ...m, thinking: false, error: true, text: `⚠ ${msg}` } : m))
    } finally { setBusy(false) }
  }

  async function startRecording() {
    if (busy || recording) return
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
      setMsgs(p => [...p, { id: `e-${Date.now()}`, role: 'assistant', error: true, text: `⚠ ${t('Voice recording isn’t supported on this device/browser.')}` }])
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const mr = new MediaRecorder(stream)
      chunksRef.current = []
      mr.ondataavailable = e => { if (e.data.size) chunksRef.current.push(e.data) }
      mr.onstop = () => {
        stream.getTracks().forEach(t => t.stop())
        const blob = new Blob(chunksRef.current, { type: mr.mimeType || 'audio/webm' })
        if (blob.size > 0) void sendVoice(blob)
      }
      mediaRef.current = mr
      mr.start()
      setRecording(true)
    } catch {
      setMsgs(p => [...p, { id: `e-${Date.now()}`, role: 'assistant', error: true, text: `⚠ ${t('Microphone permission was denied. Allow mic access to ask by voice.')}` }])
    }
  }

  function stopRecording() {
    if (mediaRef.current && recording) { mediaRef.current.stop(); setRecording(false) }
  }

  function toggleRecord() { if (recording) stopRecording(); else void startRecording() }

  async function openThread(c: ConversationSummary) {
    setBusy(true)
    try {
      const turns = await getConversationTurns(c.id)
      conversationId.current = c.id
      setMsgs(turns.map((tn, i) => ({ id: `t-${i}`, role: tn.role, text: tn.content })))
      setSos(null)
    } catch { /* ignore */ } finally { setBusy(false) }
  }
  function newQuestion() { conversationId.current = undefined; setMsgs([]); setSos(null); setInput('') }

  const lastUserText = useMemo(() => [...msgs].reverse().find(m => m.role === 'user')?.text || '', [msgs])

  if (noPatient) {
    return (
      <AppShell active="ask" title={t('Ask PAL')}>
        <div className="page narrow"><article className="card"><p className="muted">{t('Finish setting up your profile to ask PAL about your health.')}</p><div className="row" style={{ marginTop: '.8em' }}><button className="btn pri" onClick={() => router.push('/onboarding')}>{t('Complete setup')}</button></div></article></div>
      </AppShell>
    )
  }

  return (
    <AppShell active="ask" title={t('Ask PAL')}>
      <div className="askwrap">
        <aside className="threads" aria-label={t('Past questions')}>
          <button className="btn pri newq" onClick={newQuestion}><Icon name="plus" /> {t('New question')}</button>
          <button className="btn ghost" style={{ padding: '0 .3em', minHeight: '2.6em' }} onClick={() => router.push('/history')}>{t('See all past questions')}</button>
          {threads.length > 0 && <h4>{t('Recent')}</h4>}
          {threads.slice(0, 12).map(th => (
            <button key={th.id} className="th" aria-current={conversationId.current === th.id} onClick={() => void openThread(th)}>
              {th.title || t('Untitled')}<small>{th.scope_tag && /record|phi|personal|patient/i.test(th.scope_tag) ? t('Used your record') : t('General answer')}</small>
            </button>
          ))}
        </aside>

        <div className="convo">
          <div className="scroll"><div className="inner">
            <button className="btn sec pastbtn" onClick={() => router.push('/history')}><Icon name="clock" /> {t('Past questions')}</button>

            {msgs.length === 0 && !sos && (
              <>
                <div className="pal-msg">
                  <div className="who2"><PalVoice size={30} /> PAL</div>
                  <p className="ans">{t('Ask me anything about your health — in your own language. I answer from peer-reviewed medical literature, and use your record to answer for you.')}</p>
                </div>
                <div className="suggest">
                  <button onClick={() => void ask('What is tuberculosis?')}>{t('What is tuberculosis?')}</button>
                  <button onClick={() => void ask('Is my cholesterol okay?')}>{t('Is my cholesterol okay?')}</button>
                  <button onClick={() => void ask('What are the symptoms of type 2 diabetes?')}>{t('Symptoms of type 2 diabetes?')}</button>
                </div>
              </>
            )}

            {msgs.map(m => m.role === 'user' ? (
              <div key={m.id} className="me">{m.text}</div>
            ) : (
              <div key={m.id} className="pal-msg">
                <div className="who2"><PalVoice size={28} /> PAL{m.secondLook && <span className="tag info" style={{ marginLeft: 'auto' }}><Icon name="eye" /> {t('Second look')}</span>}</div>
                {m.thinking && !m.text
                  ? <p className="ans muted">{t('Thinking…')}</p>
                  : <div className="ans" style={{ whiteSpace: m.error ? 'pre-wrap' : undefined }}>{m.error ? m.text : <Markdown text={m.text} />}</div>}
                {!m.thinking && !m.error && (
                  <div className="ansbar">
                    <CopyAnswerButton text={m.text} />
                    <button className="btn ghost second" onClick={() => void run(lastUserText, true)}>{t("Doesn't seem right? Get a second look")}</button>
                  </div>
                )}
              </div>
            ))}

            {pendingQuery && (
              <div className="sos" role="dialog" aria-label={t('Record permission')}>
                <div className="t"><Icon name="shield" /> {t('Can PAL use your health record?')}</div>
                <p style={{ margin: '.5em 0 .9em' }}>
                  {t('To answer your question accurately, PAL would like to look at your health record — your medicines, lab results and visits. Your data never leaves PAL.')}
                </p>
                <p className="muted small" style={{ marginBottom: '.9em' }}>
                  {t('You can change this anytime in Settings → Privacy.')}
                </p>
                <div style={{ display: 'grid', gap: '.5em' }}>
                  <button className="btn pri" onClick={() => void grantConsent(true)}>{t('Allow — answer using my record')}</button>
                  <button className="btn sec" onClick={() => void grantConsent(false)}>{t('No thanks — answer generally')}</button>
                </div>
              </div>
            )}

            {sos && (
              <div className="sos" role="alert">
                <div className="t"><Icon name="alert" /> {t('This may be a medical emergency')}</div>
                <p style={{ margin: '.5em 0 .9em' }}>{t("Your message mentions something urgent. Please get help now — don't wait for an answer from PAL.")}</p>
                <div style={{ display: 'grid', gap: '.5em' }}>
                  <a className="btn danger big2" href="tel:112"><Icon name="phone" /> {t('Call 112 for emergency help')}</a>
                  <a className="btn sec" href="tel:108"><Icon name="phone" /> {t('Call 108 for an ambulance')}</a>
                  <button className="btn ghost" onClick={() => setSos(null)}>{t("I'm safe, go back")}</button>
                </div>
              </div>
            )}

            <div ref={endRef} />
          </div></div>

          <div className="composer">
            <div className="askbox" style={{ boxShadow: 'none' }}>
              <button className="attach" aria-label={t('Add a report')} onClick={() => router.push('/upload')} disabled={recording}><Icon name="cam" /></button>
              <input aria-label={t('Ask a question')} placeholder={recording ? t('Listening… tap the mic to stop') : t('Ask about your health, in any language')}
                value={input} onChange={e => setInput(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') void ask(input) }} disabled={recording} />
              <button className="attach" aria-label={t('Send')} onClick={() => void ask(input)} disabled={busy || recording || !input.trim()}><Icon name="send" /></button>
              <button className="mic" aria-label={recording ? t('Stop recording') : t('Ask by voice')} onClick={toggleRecord} disabled={busy && !recording}
                style={recording ? { background: 'var(--rose-deep)' } : undefined}>
                <Icon name={recording ? 'x' : 'mic'} />
              </button>
            </div>
            <p className="fine">{recording
              ? t('Listening… speak your question in any language, then tap the mic to stop.')
              : <>{t('PAL gives health information, not a diagnosis.')} <b>{t('In an emergency call 112.')}</b></>}</p>
          </div>
        </div>
      </div>
    </AppShell>
  )
}

export default function AskPage() {
  return (
    <Suspense fallback={null}>
      <AskInner />
    </Suspense>
  )
}
