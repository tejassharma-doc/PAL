'use client'

/**
 * Nutrition — redesigned onto AppShell (pal-app.html `S.nutrition`), wired to the
 * real iNutriMon prescription via lib/nutrition-api (GET /nutrition/patient/{id}).
 *
 * The prototype's demo recipe library / plan-maker is NOT reproduced: the stored
 * payload carries recipe names + per-dish macros + day totals + targets + guidance,
 * so the page shows exactly that. No dummy data.
 */
import { useEffect, useMemo, useState } from 'react'
import { useRouter } from 'next/navigation'
import { AppShell } from '@/components/layout/AppShell'
import { Icon, type IconName } from '@/components/ui/Icon'
import {
  getPatientNutrition,
  generateNutritionMenu,
  type NutritionPrescription,
  type NutritionDay,
  type NutritionMenuItem,
} from '@/lib/nutrition-api'
import { useUiT } from '@/lib/ui-i18n'

type Tab = 'meals' | 'tips' | 'numbers'

// iNutriMon feed-time codes → human slot label + icon + sort order.
const SLOTS: { code: string; label: string; icon: IconName }[] = [
  { code: 'EM', label: 'Early morning', icon: 'sunrise' },
  { code: 'BF', label: 'Breakfast', icon: 'sun' },
  { code: 'MM', label: 'Mid morning', icon: 'apple' },
  { code: 'L', label: 'Lunch', icon: 'bowl' },
  { code: 'LU', label: 'Lunch', icon: 'bowl' },
  { code: 'T', label: 'Tea time', icon: 'cup' },
  { code: 'TE', label: 'Tea time', icon: 'cup' },
  { code: 'ME', label: 'Evening meal', icon: 'moon' },
  { code: 'EV', label: 'Evening meal', icon: 'moon' },
  { code: 'D', label: 'Dinner', icon: 'moon' },
]
function slotInfo(code: string | null): { label: string; icon: IconName } {
  const c = (code || '').trim().toUpperCase()
  const hit = SLOTS.find(s => s.code === c)
  return hit ? { label: hit.label, icon: hit.icon } : { label: code || 'Meal', icon: 'bowl' }
}

function fmtDate(iso?: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}
function num(n?: number | null): string {
  return n == null ? '—' : n.toLocaleString('en-IN')
}

/** Split stored recipe instructions into display steps. Handles newline-separated
 *  steps, inline "1. … 2. …" numbering, or a single paragraph. */
function toSteps(instructions: string): string[] {
  const byLine = instructions.split(/\r?\n/).map(s => s.trim()).filter(Boolean)
  if (byLine.length > 1) return byLine.map(s => s.replace(/^\s*\d+[.)]\s*/, '').trim())
  const byNum = instructions.split(/\s*\d+[.)]\s+/).map(s => s.trim()).filter(Boolean)
  if (byNum.length > 1) return byNum
  return [instructions.trim()]
}

/** Render one ingredient object as text (used only if the feed sends objects). */
function ingredientText(x: string | Record<string, unknown>): string {
  if (typeof x === 'string') return x
  if (x && typeof x === 'object') {
    const name = (x.name ?? x.text ?? x.label ?? x.item ?? x.ingredient) as string | undefined
    const qty = (x.quantity ?? x.qty ?? x.amount ?? x.perServing) as string | number | undefined
    const unit = (x.unit ?? x.units) as string | undefined
    const parts = [name || null, qty != null ? `- ${qty}` : null, unit || null].filter(Boolean)
    if (parts.length) return parts.join(' ')
    try { return JSON.stringify(x) } catch { return String(x) }
  }
  return String(x)
}

/** Normalize iNutriMon's `ingredientsPerServing` into a list of bullet strings.
 *  It's usually a "A - 1 g; B - 2 g; C - 3 g" string; may also be an array. */
function toIngredients(raw: NutritionMenuItem['ingredients']): string[] {
  if (!raw) return []
  if (typeof raw === 'string') {
    return raw.split(/\s*;\s*|\r?\n/).map(s => s.trim()).filter(Boolean)
  }
  if (Array.isArray(raw)) {
    return raw.map(ingredientText).map(s => s.trim()).filter(Boolean)
  }
  return []
}

/** Group a day's items by feed time, preserving first-appearance order. */
function groupBySlot(items: NutritionMenuItem[]): { code: string | null; items: NutritionMenuItem[] }[] {
  const order: string[] = []
  const map = new Map<string, NutritionMenuItem[]>()
  for (const it of items) {
    const key = (it.feed_time || '·').toUpperCase()
    if (!map.has(key)) { map.set(key, []); order.push(key) }
    map.get(key)!.push(it)
  }
  return order.map(k => ({ code: k === '·' ? null : k, items: map.get(k)! }))
}

export default function NutritionPage() {
  const router = useRouter()
  const { t } = useUiT()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [rx, setRx] = useState<NutritionPrescription | null>(null)
  const [tab, setTab] = useState<Tab>('meals')
  const [dayIdx, setDayIdx] = useState(0)
  const [open, setOpen] = useState<Set<string>>(new Set())
  const [generating, setGenerating] = useState(false)
  const [generateError, setGenerateError] = useState('')
  const toggle = (k: string) =>
    setOpen(prev => { const n = new Set(prev); n.has(k) ? n.delete(k) : n.add(k); return n })

  async function handleGenerateMenu() {
    setGenerating(true)
    setGenerateError('')
    const result = await generateNutritionMenu()
    if (result.ok) {
      setRx(result.data.has_plan && result.data.prescription ? result.data.prescription : null)
    } else {
      setGenerateError(result.error)
    }
    setGenerating(false)
  }

  useEffect(() => {
    if (typeof window === 'undefined') return
    if (!localStorage.getItem('pal_token')) { router.replace('/login'); return }
    ;(async () => {
      try {
        const res = await getPatientNutrition()
        setRx(res.has_plan && res.prescription ? res.prescription : null)
      } catch { setError(true) }
      finally { setLoading(false) }
    })()
  }, [router])

  const days = rx?.days ?? []
  const day: NutritionDay | undefined = days[dayIdx]
  const slots = useMemo(() => (day ? groupBySlot(day.items) : []), [day])

  // Index of the day whose label matches today's weekday (Mon, Tue, …), or -1.
  const todayIdx = useMemo(() => {
    const short = new Date().toLocaleDateString('en-US', { weekday: 'short' }).toLowerCase()
    return days.findIndex(d => (d.day_label || '').trim().slice(0, 3).toLowerCase() === short)
  }, [days])

  // When the plan loads, open on today's tab (without overriding later manual picks).
  useEffect(() => {
    if (todayIdx >= 0) setDayIdx(todayIdx)
  }, [todayIdx])

  // How-to guidance split by kind.
  const eat = (rx?.guidance ?? []).filter(g => (g.kind || '').toUpperCase() === 'EAT')
  const avoid = (rx?.guidance ?? []).filter(g => (g.kind || '').toUpperCase() === 'AVOID')
  const otherGuidance = (rx?.guidance ?? []).filter(g => !['EAT', 'AVOID'].includes((g.kind || '').toUpperCase()))

  const mealsPerDay = day ? new Set(day.items.map(i => (i.feed_time || '').toUpperCase())).size : 0

  return (
    <AppShell active="nutrition" title="Nutrition">
      <div className="page">
        {loading ? (
          <div className="muted" style={{ marginTop: '1em' }}>{t('Loading your plan…')}</div>
        ) : error ? (
          <>
            <h1 className="h">{t('Nutrition')}</h1>
            <div className="alertcard" style={{ marginTop: '1em' }}>
              <Icon name="alert" />
              <div><b>{t("Couldn't load your plan")}</b><span className="muted small">{t('Please try again in a moment.')}</span></div>
            </div>
          </>
        ) : !rx ? (
          <>
            <h1 className="h">{t('Nutrition')}</h1>
            <p className="lede">{t("Meals planned around your health, prescribed by your clinic's dietitian.")}</p>
            <article className="card hl empty" style={{ marginTop: '1.4em' }}>
              <div className="gicon"><Icon name="bowl" /></div>
              <div>
                <b className="gt">{t("You don't have a nutrition plan yet")}</b>
                <p className="muted">{t('When your clinic\'s dietitian prescribes a meal plan, it will appear here automatically — with your daily meals, targets and guidance.')}</p>
                <div className="row" style={{ marginTop: '.9em' }}>
                  <button className="btn sec" onClick={() => router.push('/visits')}><Icon name="cal" /> {t('See your visits')}</button>
                </div>
              </div>
            </article>
          </>
        ) : (
          <>
            {/* Header */}
            <div className="rxhead">
              <div>
                <span className="tag ok"><Icon name="leaf" /> {rx.is_current ? t('Current plan') : t('Plan')}</span>
                <h1 className="h" style={{ marginTop: '.3em' }}>{t('Your nutrition plan')}</h1>
                <p className="lede">
                  {rx.dietitian_name ? `${t('From')} ${rx.dietitian_name}` : t('From your dietitian')}
                  {rx.clinic_name ? `, ${rx.clinic_name}` : ''}. {t('Given on')} {fmtDate(rx.issued_at)}.
                </p>
              </div>
            </div>

            {/* Goal */}
            <article className="card hl goal" style={{ marginTop: '1.2em' }}>
              <div className="gicon"><Icon name="target" /></div>
              <div>
                <b className="gt">{rx.goal?.label || t('Your nutrition goal')}</b>
                {rx.goal?.summary ? <p>{rx.goal.summary}</p> : rx.consultation_summary ? <p>{rx.consultation_summary}</p> : null}
                <div className="facts">
                  {mealsPerDay ? <span><Icon name="clock" /> {mealsPerDay} {t('meals a day')}</span> : null}
                  {(rx.targets.energy_kcal_min || rx.targets.energy_kcal_max) ? (
                    <span><Icon name="bowl" /> {t('About')} {num(rx.targets.energy_kcal_max || rx.targets.energy_kcal_min)} {t('kcal a day')}</span>
                  ) : null}
                  {rx.diet_pattern ? <span><Icon name="leaf" /> {rx.diet_pattern}</span> : null}
                  {rx.cuisine ? <span><Icon name="bowl" /> {rx.cuisine}</span> : null}
                </div>
                {rx.diagnoses.length > 0 && (
                  <div className="facts" style={{ marginTop: '.4em' }}>
                    {rx.diagnoses.map((d, i) => <span key={i}><Icon name="pulse" /> {d.description || d.code}</span>)}
                  </div>
                )}
              </div>
            </article>

            {/* Tabs */}
            <div className="ntabs" role="tablist" aria-label="Plan sections">
              <button role="tab" aria-selected={tab === 'meals'} onClick={() => setTab('meals')}><Icon name="bowl" /> {t('Meals')}</button>
              <button role="tab" aria-selected={tab === 'tips'} onClick={() => setTab('tips')}><Icon name="leaf" /> {t('How to follow it')}</button>
              <button role="tab" aria-selected={tab === 'numbers'} onClick={() => setTab('numbers')}><Icon name="pulse" /> {t('Your numbers')}</button>
            </div>

            {tab === 'meals' && (
              <div>
                {days.length === 0 ? (
                  <article className="card" style={{ marginTop: '1.2em' }}>
                    <p className="muted">{t('No daily menu in this plan yet.')}</p>
                    {generateError && (
                      <div className="alertcard" style={{ margin: '.6em 0' }}>
                        <Icon name="alert" />
                        <span className="muted small">{generateError}</span>
                      </div>
                    )}
                    <div className="row" style={{ marginTop: '.8em' }}>
                      <button className="btn pri" disabled={generating} onClick={handleGenerateMenu}>
                        <Icon name="bowl" /> {generating ? t('Generating…') : t('Generate daily menu')}
                      </button>
                    </div>
                  </article>
                ) : (
                  <>
                    <div className="dayrow" role="tablist" aria-label="Day">
                      {days.map((d, i) => (
                        <button key={i} role="tab" aria-selected={i === dayIdx}
                          className={i === todayIdx ? 'is-today' : undefined} onClick={() => setDayIdx(i)}>
                          <small>{i === todayIdx ? t('Today') : d.day_label ? d.day_label.slice(0, 3) : t('Day')}</small>
                          <b>{d.day_number ?? i + 1}</b>
                        </button>
                      ))}
                    </div>
                    <h2 className="s">{day?.day_label || `${t('Day')} ${day?.day_number ?? dayIdx + 1}`}</h2>
                    <div className="meals">
                      {slots.map((grp, i) => {
                        const info = slotInfo(grp.code)
                        const kc = grp.items.reduce((a, x) => a + (x.energy_kcal || 0), 0)
                        const anyOpen = grp.items.some((_, j) => open.has(`${dayIdx}-${i}-${j}`))
                        return (
                          <article className={`meal${anyOpen ? ' open' : ''}`} key={i}>
                            <div className="mslot">
                              <span className="sico"><Icon name={info.icon} /></span>
                              <span>{t(info.label)}</span>
                              {kc > 0 ? <span className="kc">{Math.round(kc)} {t('kcal')}</span> : null}
                            </div>
                            {grp.items.map((it, j) => {
                              const key = `${dayIdx}-${i}-${j}`
                              const isOpen = open.has(key)
                              const ingList = toIngredients(it.ingredients)
                              const hasIngredients = ingList.length > 0
                              const hasRecipe = !!(it.instructions && it.instructions.trim()) || hasIngredients
                              const subline = [
                                it.servings ? `${num(it.servings)} ${it.servings === 1 ? t('serving') : t('servings')}` : null,
                                it.protein_g != null ? `${num(it.protein_g)} ${t('g protein')}` : null,
                              ].filter(Boolean).join(', ')
                              const title = <b>{it.recipe_name || t('Dish')}</b>
                              return (
                                <div className="dish" key={j}>
                                  {hasRecipe ? (
                                    <button className="mbody" type="button" aria-expanded={isOpen} onClick={() => toggle(key)}>
                                      {title}
                                      {subline ? <span>{subline}</span> : null}
                                      <span className="more2">
                                        {isOpen ? t('Hide recipe') : hasIngredients ? t('Ingredients and how to make it') : t('How to make it')}
                                        <Icon name="down" style={isOpen ? { transform: 'rotate(180deg)' } : undefined} />
                                      </span>
                                    </button>
                                  ) : (
                                    <>
                                      {title}
                                      {subline ? <span>{subline}</span> : null}
                                    </>
                                  )}
                                  {hasRecipe && isOpen ? (
                                    <div className="rwrap">
                                      <div className="macro">
                                        <div><b>{it.energy_kcal != null ? num(it.energy_kcal) : '—'}</b><span>{t('kcal')}</span></div>
                                        <div><b>{it.protein_g != null ? `${num(it.protein_g)} g` : '—'}</b><span>{t('protein')}</span></div>
                                        <div><b>{it.carb_g != null ? `${num(it.carb_g)} g` : '—'}</b><span>{t('carbs')}</span></div>
                                        <div><b>{it.fat_g != null ? `${num(it.fat_g)} g` : '—'}</b><span>{t('fat')}</span></div>
                                      </div>
                                      <p className="rtime">
                                        <Icon name="clock" />{' '}
                                        {[
                                          it.serving_qty != null ? `${num(it.serving_qty)}${it.serving_unit ? ' ' + it.serving_unit : ''} ${t('per serving')}` : null,
                                          it.servings != null ? `${t('Makes')} ${num(it.servings)} ${it.servings === 1 ? t('serving') : t('servings')}` : null,
                                        ].filter(Boolean).join('. ') || t('Makes 1 serving')}.
                                      </p>
                                      <div className={`rcols${hasIngredients && it.instructions ? ' two' : ''}`}>
                                        {hasIngredients ? (
                                          <div>
                                            <h4>{t('Ingredients')}</h4>
                                            <ul className="ing">
                                              {ingList.map((ing, k) => <li key={k}>{ing}</li>)}
                                            </ul>
                                          </div>
                                        ) : null}
                                        {it.instructions && it.instructions.trim() ? (
                                          <div>
                                            <h4>{t('How to make it')}</h4>
                                            {(() => {
                                              const steps = toSteps(it.instructions)
                                              return steps.length > 1
                                                ? <ol className="rsteps">{steps.map((s, k) => <li key={k}><span>{s}</span></li>)}</ol>
                                                : <p className="rsteptext">{steps[0]}</p>
                                            })()}
                                          </div>
                                        ) : null}
                                      </div>
                                    </div>
                                  ) : null}
                                </div>
                              )
                            })}
                          </article>
                        )
                      })}
                    </div>
                    {day?.totals?.energy_kcal != null && (
                      <p className="daytot"><Icon name="info" /> {t('This day adds up to about')} {num(day.totals.energy_kcal)} {t('kcal')}
                        {day.totals.protein_g != null ? `, ${num(day.totals.protein_g)} ${t('g protein')}` : ''}.</p>
                    )}
                  </>
                )}
              </div>
            )}

            {tab === 'tips' && (
              <div>
                {eat.length === 0 && avoid.length === 0 && otherGuidance.length === 0 && rx.instructions.length === 0 ? (
                  <p className="muted" style={{ marginTop: '1em' }}>{t('No extra guidance in this plan.')}</p>
                ) : null}

                {eat.length > 0 && (
                  <>
                    <h2 className="s"><Icon name="leaf" /> {t('Foods to eat more of')}</h2>
                    <div className="list">
                      {eat.map((g, i) => (
                        <div className="li" key={i}>
                          <span className="ic rx"><Icon name="check" /></span>
                          <span className="tx"><b>{g.text}</b>{g.source ? <span>{g.source}</span> : null}</span>
                        </div>
                      ))}
                    </div>
                  </>
                )}

                {avoid.length > 0 && (
                  <>
                    <h2 className="s"><Icon name="alert" /> {t('Best to limit or avoid')}</h2>
                    <div className="list">
                      {avoid.map((g, i) => (
                        <div className="li" key={i}>
                          <span className="ic note"><Icon name="x" /></span>
                          <span className="tx"><b>{g.text}</b>{g.source ? <span>{g.source}</span> : null}</span>
                        </div>
                      ))}
                    </div>
                  </>
                )}

                {(otherGuidance.length > 0 || rx.instructions.length > 0) && (
                  <>
                    <h2 className="s"><Icon name="info" /> {t('How to follow your plan')}</h2>
                    <div className="card tipg">
                      {[...otherGuidance.map(g => ({ text: g.text, source: g.source })), ...rx.instructions].map((t, i) => (
                        <div className="tip" key={i}><b>{t.text}</b>{t.source ? <p className="nsrc">{t.source}</p> : null}</div>
                      ))}
                    </div>
                  </>
                )}

                {rx.checkins.length > 0 && (
                  <>
                    <h2 className="s"><Icon name="pulse" /> {t('What to track')}</h2>
                    <div className="list">
                      {rx.checkins.map((c, i) => (
                        <div className="li" key={i}>
                          <span className="ic lab"><Icon name="pulse" /></span>
                          <span className="tx"><b>{c.label || c.prompt}</b><span>{[c.frequency, c.stream].filter(Boolean).join(' · ')}</span></span>
                        </div>
                      ))}
                    </div>
                  </>
                )}
              </div>
            )}

            {tab === 'numbers' && (
              <div>
                <h2 className="s" style={{ marginTop: '.4em' }}>{t('What your body needs each day')}</h2>
                <div className="tgrid">
                  <div className="card tg"><span className="tl">{t('Energy')}</span><b>{num(rx.targets.energy_kcal_max || rx.targets.energy_kcal_min)}</b><span className="tu">{t('kcal a day')}</span>
                    {rx.targets.energy_kcal_min && rx.targets.energy_kcal_max ? <span className="tn">{num(rx.targets.energy_kcal_min)}–{num(rx.targets.energy_kcal_max)}</span> : null}</div>
                  <div className="card tg"><span className="tl">{t('Protein')}</span><b>{num(rx.targets.protein_g)}</b><span className="tu">{t('grams a day')}</span></div>
                  <div className="card tg"><span className="tl">{t('Carbohydrate')}</span><b>{num(rx.targets.carb_g)}</b><span className="tu">{t('grams a day')}</span></div>
                  <div className="card tg"><span className="tl">{t('Fat')}</span><b>{num(rx.targets.fat_g)}</b><span className="tu">{t('grams a day')}</span></div>
                </div>
                <p className="small muted" style={{ marginTop: '.6em' }}>{t("Your meals are planned around these. You don't need to count anything yourself.")}</p>

                <h2 className="s">{t('Your measurements')}</h2>
                <div className="card">
                  <div className="kv">
                    <div><span>{t('Height')}</span><b>{rx.anthropometry.height_cm ? `${num(rx.anthropometry.height_cm)} cm` : '—'}</b></div>
                    <div><span>{t('Weight')}</span><b>{rx.anthropometry.weight_kg ? `${num(rx.anthropometry.weight_kg)} kg` : '—'}</b></div>
                    <div><span>{t('Body mass index (BMI)')}</span><b>{num(rx.anthropometry.bmi)}</b></div>
                    <div><span>{t('BMI status')}</span><b>{rx.anthropometry.bmi_status || '—'}</b></div>
                  </div>
                </div>

                {rx.labs.length > 0 && (
                  <>
                    <h2 className="s">{t('Relevant lab results')}</h2>
                    <div className="card">
                      <div className="tablewrap">
                        <table className="results">
                          <thead><tr><th>{t('Test')}</th><th>{t('Result')}</th><th></th></tr></thead>
                          <tbody>
                            {rx.labs.map((l, i) => (
                              <tr key={i}>
                                <td>{l.display_name || l.analyte}</td>
                                <td className="v">{l.result || (l.numeric_value != null ? `${l.numeric_value}${l.unit ? ' ' + l.unit : ''}` : '—')}</td>
                                <td>{l.flag && l.flag.toUpperCase() !== 'NORMAL' ? <span className="tag warn">{l.flag}</span> : <span className="tag ok">{t('Normal')}</span>}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  </>
                )}
              </div>
            )}

            <p className="small muted rxfoot">
              {rx.version ? `${t('Version')} ${rx.version} ${t('of your plan.')} ` : ''}
              {t('Given by')} {rx.dietitian_name || t('your dietitian')} {t('on')} {fmtDate(rx.issued_at)}. {t("When it's updated, the new version replaces this one.")}
            </p>
          </>
        )}
      </div>
    </AppShell>
  )
}
