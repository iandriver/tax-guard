// Check 4 for layers 17-19: random households, graph vs. tests/reference_layer17_19.py (Form 8801, Form 5329,
// Schedule E with Form 8582, typed from the form text). The reference gets upstream numbers (this year's tax and
// tentative minimum tax for Form 8801, AGI for the Roth limit) from the graph's own output, which the other random
// tests check; it figures the three new forms itself.
import { execFileSync } from 'node:child_process'
import { evaluate, YEAR, Y25, NO_FAMILY_CREDITS } from './year.mjs'
const N = Number(process.argv[2] || 2000)
let seed = 20261217; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = a => a[Math.floor(rnd() * a.length)]
const amt = (max, cents = rnd() < 0.3) => cents ? Math.round(rnd() * max * 100) / 100 : Math.floor(rnd() * max)
const LIM = Y25 ? 7000 : 7500
const IRA_EXCEPTIONS = [2, 3, 4, 5, 7, 8, 11, 12, 14, 16, 18, 21, 22, 23, ...(Y25 ? [] : [24])]
const cases = []
for (let id = 0; id < N; id++) {
  const filingStatus = pick(['single', 'mfj', 'mfs', 'hoh'])
  const joint = filingStatus === 'mfj'
  const scale = pick([40000, 120000, 180000, 300000])
  const people = joint ? ['you', 'spouse'] : ['you']
  const wages = Object.fromEntries(people.map(w => [w, amt(scale, false)]))
  const w2s = people.map(w => ({ employer: w, box1: wages[w], isSpouse: w === 'spouse' }))
  const input = { filingStatus, w2s, retirement: [], rentals: [], deductions: { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false, form1040Line13b: 0,
      ...(filingStatus === 'mfs' ? { spouseItemizes: false } : {}) },
    answers: { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherScheduleDItems: false, hasCapitalLossCarryover: false,
      hasOtherIncomeOrAdjustments: false, [`youBornBefore${YEAR - 64}`]: false, [`spouseBornBefore${YEAR - 64}`]: false, iraSpecialCases: false,
      iraBasisOrConversion: false, niitOtherItems: false, amtOtherItems: false, rentalSpecialCases: false, form5329OtherParts: false,
      ...(filingStatus === 'mfs' ? { mfsLivedWithSpouse: rnd() < 0.5 } : {}), ...NO_FAMILY_CREDITS } }
  if (rnd() < 0.5) input.amtCredit = { priorFilingStatus: pick(['single', 'mfj', 'mfs', 'hoh', 'qss']), prior6251Line1: amt(scale * 3, false), prior6251Line2a: amt(40000, false),
    prior6251Line2b: rnd() < 0.2 ? amt(5000, false) : 0, prior6251Line2g: rnd() < 0.2 ? amt(20000, false) : 0, prior6251Line10: amt(scale, false),
    prior6251Line11: amt(scale / 5, false), priorCarryforward: rnd() < 0.4 ? amt(20000, false) : 0, priorForeignTaxCredit: rnd() < 0.1 ? amt(300, false) : 0,
    ...(rnd() < 0.4 ? { priorQdcgtLine4: amt(scale, false), priorQdcgtLine5: amt(scale * 2, false) } : {}), specialCases: false }
  if (rnd() < 0.6) {
    input.form5329 = {}
    for (const w of people) {
      const p = { age50: rnd() < 0.4, taxableCompensation: rnd() < 0.85 ? wages[w] : amt(LIM, false), traditionalValue: amt(60000, false), rothValue: amt(60000, false) }
      if (rnd() < 0.6) p.traditionalContributions = amt(LIM * 1.4, false)
      if (rnd() < 0.6) p.rothContributions = amt(LIM * 1.4, false)
      if (rnd() < 0.15) p.traditionalExcessWithdrawn = amt(2000, false)
      if (rnd() < 0.15) p.rothExcessWithdrawn = amt(2000, false)
      if (rnd() < 0.2) { p.priorTraditionalExcess = amt(6000, false); p.traditionalDistributions = amt(3000, false) }
      if (rnd() < 0.2) p.priorRothExcess = amt(6000, false)
      if (rnd() < 0.2) { p.rmdRequired = amt(20000, false); p.rmdTaken = amt(p.rmdRequired * 1.2, false); p.rmdCorrected = rnd() < 0.5; p.rmdWaiver = false }
      input.form5329[w] = p
    }
    for (const w of people) if (rnd() < 0.4) {
      const simple = rnd() < 0.3, box1 = amt(30000, false)
      const exc = !simple || rnd() < 0.3
      const n = pick(IRA_EXCEPTIONS)
      input.retirement.push({ payer: 'IRA', ira: true, codes: simple ? 'S' : '1', box1, box2a: box1, rolledOver: 0, qcd: 0, earlyExceptionClaimed: exc,
        ...(exc ? { earlyExceptionAmount: amt(box1, false), earlyExceptionNumber: n } : {}), ...(joint ? { isSpouse5329: w === 'spouse' } : {}) })
    }
  }
  if (rnd() < 0.6) for (let k = 0, n = 1 + Math.floor(rnd() * 3); k < n; k++) {
    const type = pick(['single_family', 'multi_family', 'commercial', 'royalties'])
    if (type === 'royalties') { input.rentals.push({ propertyType: type, royalties: amt(15000, false), otherExpenses: amt(8000, false), allAtRisk: true }); continue }
    const fair = 30 + Math.floor(rnd() * 336), personal = rnd() < 0.3 ? Math.min(Math.floor(rnd() * 14), 365 - fair) : 0
    input.rentals.push({ propertyType: type, fairRentalDays: fair, personalUseDays: personal, rents: amt(40000, false), mortgageInterest: amt(20000, false),
      taxes: amt(6000, false), depreciation: amt(15000, false), repairs: amt(5000, false), ...(rnd() < 0.3 ? { priorUnallowedLoss: amt(15000, false) } : {}),
      activelyParticipated: true, allAtRisk: true, ...(personal > 0 ? { expensesAreRentalShare: true } : {}) })
  }
  if (input.rentals.length && rnd() < 0.3) {
    const grossReceipts = 1000 + amt(60000, false)
    input.businesses = [{ name: 'Shop', forProfit: true, specialCases: false, materiallyParticipated: true, grossReceipts, ...(joint ? { isSpouse: false } : {}) }]
    Object.assign(input.answers, { qbiOtherSources: false, qbiHasCarryforward: false })
    // Half of them land in the $100,000 to $150,000 phase-out, where leaving the SE tax deduction out of MAGI matters
    if (rnd() < 0.5) w2s.forEach((w, i) => { w.box1 = i ? 0 : 100000 + amt(45000, false) - grossReceipts })
  }
  cases.push({ id, input })
}
const TYPE = { single_family: 1, multi_family: 2, commercial: 4, royalties: 6 }
const rows = [], outs = {}
let skipped = 0; const stops = {}
for (const c of cases) {
  const out = evaluate(c.input)
  if (out.stops.length) { skipped++; for (const s of out.stops) stops[s.fact] = (stops[s.fact] || 0) + 1; continue }
  if (out.questions.length) { console.log(`#${c.id} q=${out.questions.map(q => `${q.where}.${q.answerKey}`).join(',')}`); skipped++; continue }
  outs[c.id] = out; if (process.env.DBG == c.id) console.error(JSON.stringify(c.input), "MAGI", out.fact("/rothMagi"), "base", out.fact("/form5329YouRothBase"), "l6", out.fact("/form5329YouRothWsLine6"))
  const F = out.fact, inp = c.input
  const row = { id: c.id, year: YEAR, filing_status: inp.filingStatus, mfs_lived_with_spouse: inp.answers.mfsLivedWithSpouse ?? false }
  if (inp.amtCredit) { const a = inp.amtCredit
    row.f8801 = { prior_status: a.priorFilingStatus, l1b: a.prior6251Line1, l2a: a.prior6251Line2a, l2b: a.prior6251Line2b, l2g: a.prior6251Line2g, l10: a.prior6251Line10,
      l11: a.prior6251Line11, ftc: a.priorForeignTaxCredit, carry: a.priorCarryforward, q4: a.priorQdcgtLine4 ?? 0, q5: a.priorQdcgtLine5 ?? 0,
      line16: F('/form1040Line16'), line19: F('/form1040Line19'), sch3_123: F('/schedule3Line1') + F('/schedule3Line2') + F('/schedule3Line3'), tmt: F('/form6251Line9') } }
  if (inp.form5329) {
    row.roth_magi = F('/adjustedGrossIncome')
    row.f5329 = {}
    for (const [w, p] of Object.entries(inp.form5329)) {
      const mine = inp.retirement.filter(r => (r.isSpouse5329 ?? false) === (w === 'spouse'))
      row.f5329[w] = { early: mine.map(r => ({ taxable: r.box1, exception: r.earlyExceptionClaimed ? r.earlyExceptionAmount : 0, simple: r.codes === 'S' })),
        trad: p.traditionalContributions, roth: p.rothContributions, trad_wd: p.traditionalExcessWithdrawn, roth_wd: p.rothExcessWithdrawn, prior_trad: p.priorTraditionalExcess,
        trad_dist: p.traditionalDistributions, prior_roth: p.priorRothExcess, age50: p.age50, comp: p.taxableCompensation, trad_value: p.traditionalValue, roth_value: p.rothValue,
        rmd_req: p.rmdRequired, rmd_taken: p.rmdTaken, rmd_corrected: p.rmdCorrected }
    }
  }
  if (inp.rentals.length) {
    row.rentals = inp.rentals.map(r => ({ type: TYPE[r.propertyType], rents: r.rents ?? 0, royalties: r.royalties ?? 0,
      expenses: ['mortgageInterest', 'taxes', 'depreciation', 'repairs', 'otherExpenses'].reduce((s, k) => s + (r[k] ?? 0), 0), prior: r.priorUnallowedLoss ?? 0,
      fair_days: r.fairRentalDays ?? 0, personal_days: r.personalUseDays ?? 0 }))
    // Form 8582 line 6 by hand: wages + taxable IRA payouts + royalty net + Schedule C profit (no other income here)
    const roy = row.rentals.filter(r => r.type === 6).reduce((s, r) => s + r.royalties - r.expenses, 0)
    row.magi_8582 = inp.w2s.reduce((s, w) => s + w.box1, 0) + inp.retirement.reduce((s, r) => s + r.box1, 0) + roy
      + (inp.businesses ?? []).reduce((s, b) => s + b.grossReceipts, 0)   // profit in full: the SE tax deduction is not taken off MAGI
  }
  rows.push(row)
}
const ref = Object.fromEntries(execFileSync('python3', [new URL('./reference_layer17_19.py', import.meta.url).pathname], { input: rows.map(r => JSON.stringify(r)).join('\n'), maxBuffer: 64 << 20 })
  .toString().trim().split('\n').map(l => JSON.parse(l)).map(r => [r.id, r]))
const bad = []
const seen = { f8801: 0, credit: 0, partIII: 0, carry: 0, early: 0, simple: 0, tradExcess: 0, rothExcess: 0, rothPhaseout: 0, rmd: 0, rentals: 0, allowance: 0, phaseout: 0, unallowed: 0, mfsTogether: 0 }
const eq = (a, b) => a !== null && a !== undefined && Math.abs(a - b) < 0.005
for (const r of rows) {
  const out = outs[r.id], R = ref[r.id], F = out.fact, diffs = []
  if (R.f8801) {
    for (const [l, v] of Object.entries(R.f8801)) if (!eq(F(`/form8801Line${l}`), v)) diffs.push(`8801/${l} ${F(`/form8801Line${l}`)} vs ${v}`)
    if (!eq(F('/schedule3Line6b'), Math.round(R.f8801['25']))) diffs.push(`sch3 6b ${F('/schedule3Line6b')} vs ${R.f8801['25']}`)
    seen.f8801++; if (R.f8801['25'] > 0) seen.credit++; if (R.f8801['55'] !== undefined) seen.partIII++; if (R.f8801['26'] > 0) seen.carry++
  }
  if (R.f5329) {
    let excess = 0, early = 0
    for (const [w, L] of Object.entries(R.f5329)) {
      const P = w === 'you' ? 'You' : 'Spouse'
      const p = r.f5329[w], needs = ['trad', 'roth', 'prior_trad', 'prior_roth'].some(k => (p[k] ?? 0) > 0)
      for (const [l, v] of Object.entries(L)) { if (!needs && ['10', '13'].includes(l)) continue; if (!((p.roth ?? 0) > 0 || (p.prior_roth ?? 0) > 0) && ['19', '21', 'rothLimit'].includes(l)) continue; const g = F(`/form5329${P}${l === 'rothLimit' ? 'RothLimit' : `Line${l}`}`); if (!eq(g, v)) diffs.push(`5329 ${w}/${l} ${g} vs ${v}`) }
      excess += L['17'] + L['25'] + L['49'] + L['55']; early += L['4']
      if (L['4'] > 0) seen.early++; if (L['4'] > L['3'] * 0.1 + 0.001) seen.simple++; if (L['17'] > 0) seen.tradExcess++; if (L['25'] > 0) seen.rothExcess++; if (L['55'] > 0) seen.rmd++
      if (L.rothLimit > 0 && L.rothLimit % 10 === 0 && L.rothLimit < (Y25 ? 7000 : 7500) && L.rothLimit !== 0) seen.rothPhaseout++
    }
    const want5 = Math.round(early + (Y25 ? excess : 0) + 1e-9), want18 = Y25 ? 0 : Math.round(excess + 1e-9)
    if (Math.abs(F('/schedule2Line5') - want5) > 1) diffs.push(`sch2 line5 ${F('/schedule2Line5')} vs ~${want5}`)
    if (!Y25 && Math.abs(F('/schedule2Line18') - want18) > 1) diffs.push(`sch2 line18 ${F('/schedule2Line18')} vs ~${want18}`)
  }
  if (R.sche) {
    const S = out.scheduleE
    R.sche.properties.forEach((p, i) => { for (const k of ['line21', 'line22']) if (k in S.properties[i] && S.properties[i][k] !== undefined && !eq(S.properties[i][k], p[k])) diffs.push(`schE ${i}/${k} ${S.properties[i][k]} vs ${p[k]}`)
      if (!eq(S.properties[i].unallowedCarriedForward ?? 0, p.unallowed)) diffs.push(`schE ${i}/unallowed ${S.properties[i].unallowedCarriedForward} vs ${p.unallowed}`) })
    for (const k of ['line24', 'line25', 'line26']) if (!eq(S[k], R.sche[k])) diffs.push(`schE ${k} ${S[k]} vs ${R.sche[k]}`)
    if (!eq(F('/form8582Line9'), R.sche.line9)) diffs.push(`8582/9 ${F('/form8582Line9')} vs ${R.sche.line9}`)
    if (F('/schedule1Line5') !== Math.round(R.sche.line26 + 1e-9) && Math.abs(F('/schedule1Line5') - R.sche.line26) > 0.5) diffs.push(`sch1 line5 ${F('/schedule1Line5')} vs ${R.sche.line26}`)
    seen.rentals++; if (R.sche.line9 > 0) seen.allowance++; if (R.sche.line9 > 0 && R.sche.line9 < 25000 && R.sche.carryforward > 0) seen.phaseout++
    if (R.sche.carryforward > 0) seen.unallowed++; if (r.mfs_lived_with_spouse) seen.mfsTogether++
  }
  if (diffs.length) bad.push(`#${r.id} ${r.filing_status} ${diffs.slice(0, 6).join('; ')}`)
}
for (const b of bad.slice(0, 15)) console.log(b)
console.log(`  exercised: ${Object.entries(seen).map(([k, v]) => `${k} ${v}`).join(', ')}; skipped ${skipped} (stops: ${JSON.stringify(stops)})`)
console.log(`Random Form 8801 / Form 5329 / Schedule E cross-check (${YEAR}): ${rows.length - bad.length} of ${rows.length} households agree with the independent reference.`)
process.exit(bad.length || rows.length < N * 0.6 ? 1 : 0)
