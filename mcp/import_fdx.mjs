// Import FDX Tax (Financial Data Exchange) documents into this tool's input format.
// Accepts FDX JSON (any version with the same field names; tested on v6.6.0 samples) and
// "Intelligent Tax Document" PDFs, which carry the same JSON in the PDF Info entry /fdxJson.
// Never guesses: anything the graph doesn't encode is listed under needs_attention or not_used.
import fs from 'node:fs'
import path from 'node:path'
import { PDFDocument, PDFName, PDFString, PDFHexString } from 'pdf-lib'

const num = v => (v === undefined || v === null || v === '' ? undefined : Number(v))
const nz = v => num(v) !== undefined && num(v) !== 0
const issuerName = f => f.issuer?.businessName?.name1 || [f.issuer?.individualName?.first, f.issuer?.individualName?.last].filter(Boolean).join(' ') || 'unknown issuer'
const mask = t => (t ? String(t).replace(/\d(?=[\d-]{4})/g, '•') : undefined)

/** Pull FDX JSON text out of an Intelligent Tax Document PDF. Returns null if the PDF has none. */
export async function fdxJsonFromPdf(bytes) {
  const doc = await PDFDocument.load(bytes, { updateMetadata: false })
  const info = doc.getInfoDict()
  const v = info.get(PDFName.of('fdxJson'))
  if (!v) return null
  const text = v instanceof PDFHexString || v instanceof PDFString ? v.decodeText() : String(v)
  return { json: text, version: info.get(PDFName.of('fdxVersion'))?.decodeText?.(), software: info.get(PDFName.of('fdxSoftwareId'))?.decodeText?.() }
}

const INT_MAP = { interestIncome: 'box1', earlyWithdrawalPenalty: 'box2', usBondInterest: 'box3', federalTaxWithheld: 'box4', foreignTaxPaid: 'box6',
  taxExemptInterest: 'box8', specifiedPabInterest: 'box9', marketDiscount: 'box10', bondPremium: 'box11', usBondPremium: 'box12', taxExemptBondPremium: 'box13' }
const INT_ATTENTION = { investmentExpenses: 'Box 5 investment expenses: not deductible for individuals, not used',
  nomineeAdjustment: 'Nominee adjustment: interest received for someone else (answer hasOutOfScopeInterestItems: true)',
  oidAdjustment: 'OID adjustment: Form 1099-OID rules are not encoded', accruedInterestAdjustment: 'Accrued interest adjustment: not encoded (answer hasOutOfScopeInterestItems: true)',
  usSavingsBondAdjustment: 'Savings bond adjustment: check whether the Form 8815 exclusion applies', otherAdjustment: 'Other adjustment from the issuer: review the statement',
  bondPremiumAdjustment: 'Bond premium adjustment from the issuer: review before using box 11', usBondPremiumAdjustment: 'Treasury bond premium adjustment: review before using box 12',
  exemptBondPremiumAdjustment: 'Tax-exempt bond premium adjustment: review before using box 13', privateActivityBondAdjustment: 'Private activity bond adjustment: review before using box 9' }
const DIV_MAP = { ordinaryDividends: 'box1a', qualifiedDividends: 'box1b', totalCapitalGain: 'box2a', unrecaptured1250Gain: 'box2b', section1202Gain: 'box2c',
  collectiblesGain: 'box2d', section897Dividends: 'box2e', section897CapitalGain: 'box2f', nonTaxableDistribution: 'box3', federalTaxWithheld: 'box4',
  section199ADividends: 'box5', investmentExpenses: 'box6', foreignTaxPaid: 'box7', taxExemptInterestDividend: 'box12', specifiedPabInterestDividend: 'box13' }
const DIV_ATTENTION = { cashLiquidation: 'Box 9 cash liquidation distributions: not encoded', nonCashLiquidation: 'Box 10 noncash liquidation distributions: not encoded',
  qualifiedDividendsNotEligible: 'Issuer reports dividends in box 1b that may not meet the holding period: answer holdingPeriodMet carefully' }
const MORT_MAP = { mortgageInterest: 'box1', outstandingPrincipal: 'box2', overpaidRefund: 'box4', mortgageInsurance: 'box5', pointsPaid: 'box6' }
const W2_MAP = { wages: 'box1', federalTaxWithheld: 'box2', socialSecurityWages: 'box3', socialSecurityTaxWithheld: 'box4', medicareWages: 'box5',
  medicareTaxWithheld: 'box6', socialSecurityTips: 'box7', allocatedTips: 'box8', dependentCareBenefit: 'box10', nonQualifiedPlan: 'box11' }
const RECOGNIZED_NOT_ENCODED = { tax1099G: '1099-G',
  tax1099Oid: '1099-OID', tax1098E: '1098-E', tax1098T: '1098-T', tax1065K1: 'Schedule K-1 (1065)', tax1120SK1: 'Schedule K-1 (1120-S)', tax1041K1: 'Schedule K-1 (1041)' }

function saleFrom(d, kind, where, attention) {
  const s = { description: d.saleDescription || d.securityName || d.digitalAssetName || undefined,
    form: kind, proceeds: num(kind === '1099b' ? d.salesPrice : d.proceeds), basis: num(d.costBasis),
    basisReportedToIrs: d.basisReported === true, washSale: num(d.washSaleLossDisallowed), marketDiscount: num(d.accruedMarketDiscount),
    withholding: num(d.federalTaxWithheld), ordinaryBox: d.ordinary === true || undefined, collectiblesOrQofBox: (d.collectible === true || d.qof === true) || undefined,
    lossNotAllowedBox: d.lossNotAllowed === true || undefined }
  if (d.longOrShort === 'SHORT') s.term = 'short'
  else if (d.longOrShort === 'LONG') s.term = 'long'
  else attention.push({ where, note: `Holding period not given (${d.longOrShort ?? 'blank'}): ask the filer for purchase and sale dates` })
  for (const k of Object.keys(s)) if (s[k] === undefined) delete s[k]
  if (d.correctedCostBasis !== undefined) attention.push({ where, note: `Broker's supplemental statement shows a corrected basis of ${d.correctedCostBasis} (box shows ${d.costBasis ?? 'blank'}). If these are employer-plan shares, use it as correctBasis after the filer confirms (rule sale.employer_stock_basis).`, suggest: { correctBasis: num(d.correctedCostBasis) } })
  if (Array.isArray(d.adjustmentCodes) && d.adjustmentCodes.length) attention.push({ where, note: `Broker lists Form 8949 adjustment codes ${d.adjustmentCodes.map(a => `${a.code} ${a.amount}`).join(', ')}. Only W (wash sale) and B (basis) are encoded; review any others.` })
  if (d.grossOrNet === 'NET') attention.push({ where, note: 'Proceeds are reported net of option premiums: check the Form 8949 instructions' })
  if (d.investmentSaleType === 'CRYPTOCURRENCY' && kind === '1099b') attention.push({ where, note: 'A digital asset sale reported on a 1099-B: confirm whether it belongs in Form 8949 boxes G-L' })
  if (d.stablecoinProceeds || d.nftProceeds) attention.push({ where, note: 'Stablecoin or NFT aggregate reporting: check whether special reporting applies' })
  return { sale: s, brokerBox: d.checkboxOnForm8949 }
}

/** Convert parsed FDX JSON into { input, items, needs_attention, not_used }. */
export function fromFdx(fdx, sourceLabel, meta = {}, acc = newResult()) {
  for (const k of ['w2s', 'retirement', 'interest', 'dividends', 'sales', 'mortgages', 'vehicleLoans', 'nec', 'misc', 'k1099', 'sa1099']) acc.input[k] ||= []
  const input = acc.input, items = acc.items, attention = acc.needs_attention, notUsed = acc.not_used, brokerBoxes = acc.broker8949Boxes
  for (const entry of fdx.forms || []) {
    const [type, f] = Object.entries(entry)[0]
    const src = { file: sourceLabel, type, issuer: issuerName(f), issuerTin: mask(f.issuer?.tin), taxFormId: f.taxFormId, fdxVersion: meta.version, software: meta.software, provenance: 'issuer data file (exact values)' }
    if (f.taxYear !== 2026) { attention.push({ where: src.issuer, note: `Form is for tax year ${f.taxYear}, not 2026: not imported` }); continue }
    if (f.corrected === true) attention.push({ where: src.issuer, note: 'This is a CORRECTED form: make sure the original is not also imported' })
    if (type === 'taxW2') {
      const where = `w2s[${input.w2s.length}] ${src.issuer}`
      const w = { employer: src.issuer }; for (const [k, b] of Object.entries(W2_MAP)) if (nz(f[k])) w[b] = num(f[k])
      if (Array.isArray(f.codes) && f.codes.length) w.box12 = f.codes.filter(c => nz(c.amount)).map(c => ({ code: String(c.code).toUpperCase(), amount: num(c.amount) }))
      if (f.statutory === true) w.statutoryEmployee = true
      const sl = (f.stateAndLocal || []).reduce((t, x) => t + (num(x.state?.taxWithheld) || 0) + (num(x.local?.taxWithheld) || 0), 0)
      if (sl) w.stateLocalTax = Math.round(sl * 100) / 100
      for (const o of f.other || []) if (nz(o.amount)) attention.push({ where, note: `Box 14a "${o.description}" ${o.amount}: not used. Some state disability or family-leave payroll taxes (for example CA SDI) can count as state income tax on Schedule A line 5a; check before adding.` })
      if (nz(f.esppQualified) || nz(f.esppNonQualified)) attention.push({ where, note: 'Employee stock purchase plan amounts are listed: when those shares are sold, the ordinary income belongs in their basis (rule sale.employer_stock_basis)' })
      if (f.thirdPartySickPay === true) attention.push({ where, note: 'Third-party sick pay box is checked: make sure sick pay is not counted twice if a separate W-2 from the insurer was also imported' })
      if (Array.isArray(f.occupationCodes) && f.occupationCodes.length) attention.push({ where, note: `Box 14b tipped occupation code ${f.occupationCodes.join(', ')}: tips may qualify for the Schedule 1-A deduction (not figured here)` })
      input.w2s.push(w); items.push({ ...src, target: `w2s[${input.w2s.length - 1}]`, note: 'Whose W-2 this is (you or your spouse) is not taken from the form; answer isSpouse on a joint return' })
    } else if (type === 'tax1099R') {
      const where = `retirement[${input.retirement.length}] ${src.issuer}`
      const r = { payer: src.issuer }
      for (const [k, b] of Object.entries({ grossDistribution: 'box1', taxableAmount: 'box2a', capitalGain: 'box3', federalTaxWithheld: 'box4', employeeContributions: 'box5' }))
        if (num(f[k]) !== undefined) r[b] = num(f[k])
      if (f.taxableAmountNotDetermined === true) r.box2bNotDetermined = true
      if (f.iraSepSimple === true) r.ira = true
      if (f.trumpAccount === true) r.trumpAccount = true
      r.codes = (f.distributionCodes || []).map(c => String(c).toUpperCase())
      if (!r.codes.length) { attention.push({ where, note: 'No distribution code (box 7a) in the file: read it from the form' }); delete r.codes }
      const sl = (f.stateAndLocal || []).reduce((t, x) => t + (num(x.state?.taxWithheld) || 0) + (num(x.local?.taxWithheld) || 0), 0)
      if (sl) r.stateLocalTax = Math.round(sl * 100) / 100
      if (nz(f.netUnrealizedAppreciation)) attention.push({ where, note: `Box 6 net unrealized appreciation ${f.netUnrealizedAppreciation} in employer stock: not taxed now; it becomes basis-related gain when the shares are sold (Pub. 575)` })
      if (nz(f.allocableToIRR)) attention.push({ where, note: `Box 10 amount allocable to an in-plan Roth rollover ${f.allocableToIRR}: may matter for the 10% additional tax (Form 5329)` })
      input.retirement.push(r); items.push({ ...src, target: `retirement[${input.retirement.length - 1}]` })
    } else if (type === 'tax1099Int') {
      const it = { payer: src.issuer }; for (const [k, b] of Object.entries(INT_MAP)) if (nz(f[k])) it[b] = num(f[k])
      for (const [k, n] of Object.entries(INT_ATTENTION)) if (nz(f[k])) attention.push({ where: `interest[${input.interest.length}] ${src.issuer}`, note: `${n} (${f[k]})` })
      input.interest.push(it); items.push({ ...src, target: `interest[${input.interest.length - 1}]` })
    } else if (type === 'tax1099Div') {
      const it = { payer: src.issuer }; for (const [k, b] of Object.entries(DIV_MAP)) if (nz(f[k])) it[b] = num(f[k])
      for (const [k, n] of Object.entries(DIV_ATTENTION)) if (nz(f[k])) attention.push({ where: `dividends[${input.dividends.length}] ${src.issuer}`, note: `${n} (${f[k]})` })
      input.dividends.push(it); items.push({ ...src, target: `dividends[${input.dividends.length - 1}]` })
    } else if (type === 'tax1099B' || type === 'tax1099Da') {
      const kind = type === 'tax1099B' ? '1099b' : '1099da'
      const rows = (type === 'tax1099B' ? f.securityDetails : f.digitalAssetDetails) || []
      for (const d of rows) {
        const where = `sales[${input.sales.length}] ${src.issuer}`
        const { sale, brokerBox } = saleFrom(d, kind, where, attention)
        input.sales.push(sale); items.push({ ...src, target: `sales[${input.sales.length - 1}]` }); brokerBoxes.push(brokerBox)
      }
      for (const k of ['profitOnClosedContracts', 'unrealizedProfitOpenContractsBegin', 'unrealizedProfitOpenContractsEnd', 'aggregateProfitOnContracts'])
        if (nz(f[k])) { attention.push({ where: src.issuer, note: `Section 1256 contracts (${k} ${f[k]}): Form 6781 is not encoded; answer hasOtherScheduleDItems: true` }); break }
      if (nz(f.bartering)) attention.push({ where: src.issuer, note: `Bartering ${f.bartering}: not encoded` })
      if (nz(f.federalTaxWithheld) && !rows.some(r => nz(r.federalTaxWithheld))) attention.push({ where: src.issuer, note: `Form-level withholding ${f.federalTaxWithheld} is not on any sale row: add it to one sale's withholding` })
    } else if (type === 'tax1098') {
      const m = { lender: src.issuer }; for (const [k, b] of Object.entries(MORT_MAP)) if (nz(f[k])) m[b] = num(f[k])
      if (nz(f.propertyTax)) attention.push({ where: `mortgages[${input.mortgages.length}]`, note: `Lender paid property tax of ${f.propertyTax} from escrow: a starting point for deductions.realEstateTax, not the whole answer`, suggest: { realEstateTax: num(f.propertyTax) } })
      if (num(f.mortgagedProperties) > 1) attention.push({ where: `mortgages[${input.mortgages.length}]`, note: 'More than one property secures this loan: see Pub. 936' })
      input.mortgages.push(m); items.push({ ...src, target: `mortgages[${input.mortgages.length - 1}]` })
    } else if (type === 'tax1098Vli') {
      // Form 1098-VLI: new-vehicle loan interest (Schedule 1-A Part IV). The VIN is not copied into the output.
      const where = `vehicleLoans[${input.vehicleLoans.length}] ${src.issuer}`
      const v = { lender: src.issuer }
      if (num(f.vehicleLoanInterest) !== undefined) v.interest = num(f.vehicleLoanInterest)
      if (f.originationDate && f.originationDate < '2025-01-01') { v.loanQualifies = false; attention.push({ where, note: `Loan originated ${f.originationDate}, before 2025: its interest doesn't qualify` }) }
      else attention.push({ where, note: 'Ask the filer: bought new (original use), for personal use, secured by the vehicle, and not a lease? Check final assembly in the U.S. from the vehicle label or the VIN (newVehicle, assembledInUs, loanQualifies)' })
      if (f.carYear && f.acquisitionDate && Number(f.carYear) < Number(String(f.acquisitionDate).slice(0, 4)) - 1)
        attention.push({ where, note: `Model year ${f.carYear}, bought ${f.acquisitionDate}: confirm it was new; a used vehicle doesn't qualify` })
      if (nz(f.interestRefund)) attention.push({ where, note: `Interest refund ${f.interestRefund} shown: if it refunds interest paid in 2026, subtract it from interest before entering` })
      input.vehicleLoans.push(v); items.push({ ...src, target: `vehicleLoans[${input.vehicleLoans.length - 1}]` })
    } else if (type === 'tax1099Nec') {
      // Form 1099-NEC: self-employment pay. The recipient's name, TIN and address are not copied into the output.
      const where = `nec[${input.nec.length}] ${src.issuer}`
      const n = { payer: src.issuer }
      for (const [k, b] of Object.entries({ nonEmployeeCompensation: 'box1a', tips: 'box1b', overtime: 'box1d', excessGolden: 'box3', federalTaxWithheld: 'box4' })) if (nz(f[k])) n[b] = num(f[k])
      attention.push({ where, note: 'Ask the filer: is this from their own business or side work (selfEmploymentIncome)? If so, it belongs in a Schedule C business under businesses, and that business\'s grossReceipts must include it, along with any income that had no 1099.' })
      if (nz(f.tips) || nz(f.overtime)) attention.push({ where, note: 'Tips or overtime on a 1099-NEC: the Schedule 1-A deduction for these is not encoded (the tool will stop)' })
      if (f.payerDirectSales === true) attention.push({ where, note: 'Box 2 checked (direct sales of $5,000 or more for resale): income from reselling goes on Schedule C' })
      input.nec.push(n); items.push({ ...src, target: `nec[${input.nec.length - 1}]` })
    } else if (type === 'tax1099Misc') {
      // Form 1099-MISC (layer 12). The recipient's name, TIN and address are not copied into the output.
      const where = `misc[${input.misc.length}] ${src.issuer}`
      const m = { payer: src.issuer }
      for (const [k, b] of Object.entries({ rents: 'box1', royalties: 'box2', otherIncome: 'box3', federalTaxWithheld: 'box4', fishingBoatProceeds: 'box5', medicalHealthPayment: 'box6',
        substitutePayments: 'box8', cropInsurance: 'box9', grossAttorney: 'box10', fishPurchased: 'box11', section409ADeferrals: 'box12', tips: 'box13a', overtime: 'box14',
        nonQualifiedDeferredCompensation: 'box15' })) if (nz(f[k])) m[b] = num(f[k])
      if (nz(f.otherIncome)) attention.push({ where, note: 'Ask the filer what box 3 is: business income (box3Business: true, and add it to a Schedule C), a prize or award (box3PrizeOrAward), or other income such as taxable damages' })
      if (f.payerDirectSales === true) attention.push({ where, note: 'Box 7 checked (direct sales of $5,000 or more for resale): income from reselling goes on Schedule C' })
      if (nz(f.excessGolden)) attention.push({ where, note: `Excess golden parachute payments ${f.excessGolden}: the 20% excise tax is not encoded` })
      input.misc.push(m); items.push({ ...src, target: `misc[${input.misc.length - 1}]` })
    } else if (type === 'tax1099K') {
      // Form 1099-K (layer 12): the gross amount is not income by itself; the filer splits it.
      const where = `k1099[${input.k1099.length}] ${src.issuer}`
      const k = { filer: src.issuer }
      for (const [x, b] of Object.entries({ grossAmount: 'box1a', tips: 'box1c', federalTaxWithheld: 'box4' })) if (nz(f[x])) k[b] = num(f[x])
      attention.push({ where, note: 'Ask the filer how box 1a splits: business sales (allBusiness), money from friends or family, reimbursements or mistakes (errorPart), personal things sold at a loss (personalLossPart) or at a gain (personalGainPart). Box 1a is gross, before fees and refunds.' })
      input.k1099.push(k); items.push({ ...src, target: `k1099[${input.k1099.length - 1}]` })
    } else if (type === 'tax1099Sa') {
      // Form 1099-SA (layer 12): HSA, Archer MSA or MA MSA distributions
      const where = `sa1099[${input.sa1099.length}] ${src.issuer}`
      const a = { payer: src.issuer, code: String(f.distributionCode ?? '').trim() || undefined, account: f.hsa === true && !f.archerAccount && !f.medicalSavingsAccount ? 'hsa' : f.hsa === true ? undefined : f.archerAccount ? 'archer' : f.medicalSavingsAccount ? 'ma' : undefined }
      if (nz(f.grossDistribution)) a.box1 = num(f.grossDistribution)
      if (nz(f.earnings)) a.box2 = num(f.earnings)
      if (!a.code) attention.push({ where, note: 'No distribution code (box 3): type it from the form' })
      if (!a.account) attention.push({ where, note: 'Box 5 account type is unclear (HSA, Archer MSA or MA MSA): set account from the form' })
      attention.push({ where, note: 'Add the owner to hsa (one item per person) and ask how much of this paid qualified medical expenses (qualifiedMedicalExpenses)' })
      for (const k of Object.keys(a)) if (a[k] === undefined) delete a[k]
      input.sa1099.push(a); items.push({ ...src, target: `sa1099[${input.sa1099.length - 1}]` })
    } else if (type === 'taxSsa1099' || type === 'taxRrb1099') {
      // Social Security forms come from SSA/RRB, not from FDX data providers; no published sample to verify field names against, so nothing is guessed.
      const form = type === 'taxSsa1099' ? 'ssa' : 'rrb'
      notUsed.push({ ...src, note: `${form === 'ssa' ? 'SSA-1099' : 'RRB-1099'}: not read automatically (no sample file to check field names); enter it by hand under socialSecurity` })
      attention.push({ where: src.issuer, note: `Type boxes 3, 4, 5 and ${form === 'ssa' ? '6' : '10'} from the ${form === 'ssa' ? 'SSA-1099' : 'RRB-1099'} into socialSecurity (form: "${form}"). Benefits are covered, so this alone does not mean other income.` })
    } else {
      notUsed.push({ ...src, note: RECOGNIZED_NOT_ENCODED[type] ? `${RECOGNIZED_NOT_ENCODED[type]}: recognized but not encoded yet; don't drop it from the return` : `${type}: not encoded` })
      if (!attention.some(a => a.answer?.hasOtherIncomeOrAdjustments)) attention.push({ where: src.issuer, note: 'At least one form was not imported (see not_used). Its income still counts: answer hasOtherIncomeOrAdjustments: true and give the full AGI.', answer: { hasOtherIncomeOrAdjustments: true } })
    }
  }
  return acc
}
const newResult = () => ({ input: {}, items: [], needs_attention: [], not_used: [], broker8949Boxes: [] })
const tidy = r => { for (const k of Object.keys(r.input)) if (!r.input[k].length) delete r.input[k]; return r }
export const fromFdxJson = (fdx, label, meta) => tidy(fromFdx(fdx, label, meta))

/** Read files (FDX .json or Intelligent Tax Document .pdf) and merge them. */
export async function importFiles(paths) {
  const out = newResult()
  for (const p of paths) {
    const bytes = fs.readFileSync(p)
    let text, meta = {}
    if (bytes.subarray(0, 5).toString() === '%PDF-') {
      const r = await fdxJsonFromPdf(bytes)
      if (!r) { out.needs_attention.push({ where: path.basename(p), note: 'This PDF has no embedded tax data (not an Intelligent Tax Document). Read it as a picture instead, and have the filer confirm every number.' }); continue }
      text = r.json; meta = r
    } else text = bytes.toString('utf8')
    let fdx
    try { fdx = JSON.parse(text) } catch (e) { out.needs_attention.push({ where: path.basename(p), note: 'Not valid FDX JSON. (The parser\'s message is not shown because it quotes the file\'s contents, which can hold names or SSNs.) Check that this is the issuer\'s .json download, not a PDF or a page saved from a browser.' }); continue }
    fromFdx(fdx, path.basename(p), meta, out)
  }
  return tidy(out)
}
