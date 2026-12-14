// What-if scenarios (tool tax_what_if): run the same checked return several ways and compare.
//
// Every scenario is the base input with a change applied, run through the same engine, so a what-if uses exactly the
// rules the return uses: no separate estimate. Three kinds of change:
//   patch    a JSON merge patch on the input (objects merge, arrays and plain values replace; null removes a key)
//   append   items added to the input's lists, e.g. { retirement: [ {...1099-R...} ] }
//   rothConversion { person, amounts: [...] }  one scenario per amount: a traditional IRA payout moved into a Roth IRA
//            (a 1099-R with convertedToRoth), the common "how much should I convert" question
// For each scenario it reports AGI, taxable income, the tax pieces, total tax, refund or balance due, the change from
// the base, the rate on the step from the previous scenario, and the marginal rate on the next $1,000 of interest
// (which picks up phase-outs, Social Security taxation, NIIT and AMT the same way the return does).

const c2 = x => Math.round(x * 100) / 100
const c4 = x => Math.round(x * 10000) / 10000   // rates
const ENG = {}
async function eng(y) { const spec = `./engine.mjs?year=${y}`; return ENG[y] ??= await import(spec) }

export function mergePatch(target, patch) {
  if (patch === null || typeof patch !== 'object' || Array.isArray(patch)) return structuredClone(patch)
  const out = target && typeof target === 'object' && !Array.isArray(target) ? structuredClone(target) : {}
  for (const [k, v] of Object.entries(patch)) {
    if (v === null) delete out[k]
    else out[k] = mergePatch(out[k], v)
  }
  return out
}

// The amounts one scenario is judged on. Total tax is Form 1040 line 22 plus the Schedule 2 taxes the checker figures;
// the balance counts withholding and refundable credits (estimated payments are not in the input, so they are left out).
function numbers(out) {
  const f = p => out.fact(p) ?? 0
  const other = { selfEmploymentTax: f('/schedule2Line4'), earlyPayoutAndIraTaxes: f('/schedule2Line5') + f('/schedule2Line18'), netInvestmentIncomeTax: f('/schedule2Line6'),
    additionalMedicareTax: f('/schedule2Line11'), hsaAdditionalTax: f('/schedule2Line13c') }
  const refundable = f('/form1040Line27a') + f('/form1040Line28') + f('/form1040Line29')
  const withholding = f('/form1040Line25a') + f('/form1040Line25b') + f('/form1040Line25c') + f('/schedule3Line11')
  const totalTax = f('/form1040Line22') + Object.values(other).reduce((a, b) => a + b, 0)
  return { agi: out.fact('/form1040Line11a') ?? out.fact('/adjustedGrossIncome'), taxableIncome: f('/form1040Line15'), regularTax: f('/form1040Line16'),
    amt: f('/schedule2Line2'), credits: f('/form1040Line21'), otherTaxes: other, totalTax: c2(totalTax), refundableCredits: c2(refundable), withholding: c2(withholding),
    refundOrOwed: c2(withholding + refundable - totalTax) }
}

function changedLines(a, b) {   // form lines that moved between two runs, biggest first
  const before = Object.fromEntries(a.lines.map(l => [l.fact, l]))
  return b.lines.filter(l => typeof l.value === 'number' && typeof before[l.fact]?.value === 'number' && Math.abs(l.value - before[l.fact].value) >= 0.5)
    .map(l => ({ line: l.line, from: before[l.fact].value, to: l.value, change: c2(l.value - before[l.fact].value) }))
    .sort((x, y) => Math.abs(y.change) - Math.abs(x.change))
}

/**
 * input: the tax1099_prepare input (it must run with no questions or stops)
 * opts: { scenarios: [{ name, patch?, append? }], rothConversion: { person, amounts, traditionalIraValue?, basis?, under59Half? }, probe: 1000,
 *         showLines: 12, knownKeys: top-level input names (the server passes its schema's) }
 */
export async function whatIf(input, opts = {}, { taxYear = 2026 } = {}) {
  const E = await eng(taxYear)
  const probe = opts.probe ?? 1000
  const run = inp => {
    const out = E.evaluate(inp)
    if (out.questions.length || out.stops.length) return { out, blocked: { questions: out.questions.map(q => ({ where: q.where, answerKey: q.answerKey, question: q.question })),
      stops: out.stops.map(s => s.reason) } }
    const n = numbers(out)
    const p = E.evaluate({ ...inp, interest: [...(inp.interest || []), { payer: 'what-if: next $1,000 of interest', box1: probe }] })
    const marginal = p.questions.length || p.stops.length ? null : c4((numbers(p).totalTax - n.totalTax) / probe)
    return { out, n, marginal }
  }
  const base = run(input)
  if (base.blocked) { const e = new Error(`The base return isn't finished: ${base.blocked.questions.length} questions and ${base.blocked.stops.length} stops. Answer them in tax1099_prepare first.`); e.details = base.blocked; throw e }

  const known = opts.knownKeys ? new Set(opts.knownKeys) : null   // an unknown key would be ignored silently: refuse it instead
  const checkKeys = (obj, where) => { if (known) for (const k of Object.keys(obj || {})) if (!known.has(k)) throw new Error(`${where}.${k} is not an input this checker reads. Known: ${[...known].join(', ')}`) }
  const list = (opts.scenarios || []).map(s => {
    if (!s.name) throw new Error('every scenario needs a name')
    checkKeys(s.patch, `scenario "${s.name}" patch`); checkKeys(s.append, `scenario "${s.name}" append`)
    let inp = s.patch ? mergePatch(input, s.patch) : structuredClone(input)
    for (const [k, items] of Object.entries(s.append || {})) {
      if (!Array.isArray(items)) throw new Error(`append.${k} must be a list`)
      inp[k] = [...(inp[k] || []), ...items]
    }
    return { name: s.name, input: inp, step: s.step }
  })
  if (opts.rothConversion) {
    const { person = 'you', amounts, under59Half = false, traditionalIraValue, basis } = opts.rothConversion
    if (!Array.isArray(amounts) || !amounts.length || amounts.some(a => !(a >= 0))) throw new Error('rothConversion.amounts must be a list of amounts, 0 or more')
    if (!['you', 'spouse'].includes(person)) throw new Error('rothConversion.person must be you or spouse')
    for (const a of [...amounts].sort((x, y) => x - y)) {
      const inp = structuredClone(input)
      if (a > 0) {
        inp.retirement = [...(inp.retirement || []), { payer: 'what-if: Roth conversion', ira: true, codes: under59Half ? '2' : '7', box1: a, box2a: a, rolledOver: 0, qcd: 0,
          convertedToRoth: a, ...(inp.filingStatus === 'mfj' ? { isSpouse8606: person === 'spouse' } : {}) }]
        const noBasisBefore = input.answers?.iraBasisOrConversion === false   // the filer said: no after-tax IRA money, no other conversion
        inp.answers = { ...(inp.answers || {}), iraBasisOrConversion: true }
        if (noBasisBefore) {   // so the Form 8606 basis lines are 0 for both people (the base return already says so)
          const zero = { nondeductibleContributions: 0, priorBasis: 0, rothContributionBasis: 0, rothConversionBasisPrior: 0 }
          for (const w of inp.filingStatus === 'mfj' ? ['you', 'spouse'] : ['you']) inp.form8606 = { ...(inp.form8606 || {}), [w]: { ...zero, ...(w === person ? {} : { yearEndValue: 0 }), ...(inp.form8606?.[w] || {}) } }
        }
        // Form 8606: the pro-rata rule needs the year-end value of all traditional IRAs, which falls as more is converted.
        const had = inp.form8606?.[person] || {}
        if (traditionalIraValue !== undefined) {
          inp.form8606 = { ...(inp.form8606 || {}), [person]: { nondeductibleContributions: 0, priorBasis: basis ?? 0, ...had, ...(basis !== undefined ? { priorBasis: basis } : {}), yearEndValue: Math.max(traditionalIraValue - a, 0) } }
        }
      }
      if (a > 0 && traditionalIraValue === undefined && inp.form8606?.[person]?.yearEndValue === undefined) throw new Error('rothConversion needs traditionalIraValue: the December 31 value of all traditional, SEP and SIMPLE IRAs if nothing were converted (the pro-rata rule uses what is left after each conversion). Add basis if there are after-tax contributions (last Form 8606 line 14).')
      list.push({ name: `Convert $${a.toLocaleString('en-US')} to Roth (${person})`, input: inp, step: a })
    }
  }
  if (!list.length) throw new Error('Give scenarios, rothConversion, or both')

  let prev = { n: base.n, step: 0 }
  const results = list.map(s => {
    const r = run(s.input)
    if (r.blocked) return { name: s.name, blocked: r.blocked, note: 'This change raises new questions or stops: add the answers to the scenario (patch.answers / patch.form8606) and run again.' }
    const d = (a, b) => c2(a - b)
    const row = { name: s.name, ...r.n, marginalRateNextInterest: r.marginal,
      vsBase: { agi: d(r.n.agi, base.n.agi), totalTax: d(r.n.totalTax, base.n.totalTax), refundOrOwed: d(r.n.refundOrOwed, base.n.refundOrOwed) },
      linesThatMoved: changedLines(base.out, r.out).slice(0, opts.showLines ?? 12),
      flags: r.out.flags?.map(f => f.description ?? f.fact) ?? [] }
    if (s.step !== undefined && s.step !== prev.step) row.rateOnThisStep = c4((r.n.totalTax - prev.n.totalTax) / (s.step - prev.step))
    if (s.step !== undefined) prev = { n: r.n, step: s.step }
    return row
  })
  return {
    taxYear,
    base: { ...base.n, marginalRateNextInterest: base.marginal },
    scenarios: results,
    notes: ['Total tax = Form 1040 line 22 plus the Schedule 2 taxes the checker figures. refundOrOwed counts withholding and refundable credits, not estimated payments.',
      `marginalRateNextInterest: extra total tax on the next $${probe.toLocaleString('en-US')} of taxable interest, as a share of it. It includes phase-outs, Social Security taxation, NIIT and AMT, so it can be far from the bracket rate.`,
      'rateOnThisStep: extra total tax divided by the extra amount since the previous step of a sweep (the average rate on that slice).',
      ...(opts.rothConversion ? ['A conversion also changes next year: IRA basis (tax_ira_basis), the five-year clock for the converted money, Medicare premiums two years later (IRMAA, not figured here), and state tax (not figured).'] : [])],
  }
}
