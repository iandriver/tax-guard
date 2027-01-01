// The private identity page: names, SSNs, address, dependents and bank details go from the filer's
// browser straight into the final PDFs, on this computer. The assistant and the chat never see them.
//
// How it stays private (each point is tested in tests/identity.test.mjs):
//  - The page is served on 127.0.0.1 only (never the network), at a path with 32 random bytes in it.
//  - Requests with another Host header are refused (stops a web page from reaching it through DNS tricks),
//    and a form post must carry a one-time code from the page and come from the page itself (Origin check).
//  - It works once: after a good submit, or 15 minutes, or too many bad requests, the server closes.
//  - Values live only in memory while the PDFs are filled. Nothing is logged. The receipt and every tool
//    answer list only which boxes were filled ("Form 1040: your SSN"), never the values or any hash of them
//    (a hash of a 9-digit SSN can be reversed by trying all billion numbers).
//  - Drafts stay as they were. Final forms go to their own owner-only folder; synced folders are refused.
// Limits: whoever controls this computer, or software running as the filer, can read the final folder.
// An assistant with file access could open those PDFs: block that folder (see PRIVACY.md).
import fs from 'node:fs'
import path from 'node:path'
import http from 'node:http'
import crypto from 'node:crypto'
import { PDFDocument } from 'pdf-lib'
import { prepareOutDir, writePrivate } from './privacy.mjs'
import { verifyFilled, RECEIPT } from './fill_forms.mjs'
import { sha256 } from './provenance.mjs'

export const IDENTITY_RECEIPT = 'identity_receipt.json'
const T = 'topmostSubform[0].'
const P1 = T + 'Page1[0].', P2 = T + 'Page2[0].'

// ---------- Where each item goes (2025 forms; field names read from the IRS PDFs) ----------
export const F1040 = {
  you: { first: P1 + 'f1_14[0]', last: P1 + 'f1_15[0]', ssn: P1 + 'f1_16[0]' },
  spouse: { first: P1 + 'f1_17[0]', last: P1 + 'f1_18[0]', ssn: P1 + 'f1_19[0]' },
  address: { street: P1 + 'Address_ReadOrder[0].f1_20[0]', apt: P1 + 'Address_ReadOrder[0].f1_21[0]', city: P1 + 'Address_ReadOrder[0].f1_22[0]',
    state: P1 + 'Address_ReadOrder[0].f1_23[0]', zip: P1 + 'Address_ReadOrder[0].f1_24[0]',
    country: P1 + 'Address_ReadOrder[0].f1_25[0]', province: P1 + 'Address_ReadOrder[0].f1_26[0]', postal: P1 + 'Address_ReadOrder[0].f1_27[0]' },
  status: { single: P1 + 'Checkbox_ReadOrder[0].c1_8[0]', mfj: P1 + 'Checkbox_ReadOrder[0].c1_8[1]', mfs: P1 + 'Checkbox_ReadOrder[0].c1_8[2]', hoh: P1 + 'c1_8[0]', qss: P1 + 'c1_8[1]' },
  mfsSpouseName: P1 + 'Checkbox_ReadOrder[0].f1_28[0]',
  hohChildName: P1 + 'f1_29[0]',
  dependent: i => ({ first: `${P1}Table_Dependents[0].Row1[0].f1_${31 + i}[0]`, last: `${P1}Table_Dependents[0].Row2[0].f1_${35 + i}[0]`,
    ssn: `${P1}Table_Dependents[0].Row3[0].f1_${39 + i}[0]`, relationship: `${P1}Table_Dependents[0].Row4[0].f1_${43 + i}[0]` }),
  moreThanFour: P1 + 'Dependents_ReadOrder[0].c1_11[0]',
  bank: { routing: P2 + 'RoutingNo[0].f2_32[0]', checking: P2 + 'c2_16[0]', savings: P2 + 'c2_16[1]', account: P2 + 'AccountNo[0].f2_33[0]' },
  occupation: { you: P2 + 'f2_40[0]', spouse: P2 + 'f2_42[0]' },
  ipPin: { you: P2 + 'f2_41[0]', spouse: P2 + 'f2_43[0]' },
  phone: P2 + 'f2_44[0]', email: P2 + 'f2_45[0]',
}
// "Name(s) shown on return" and SSN at the top of every other form (and of page 2 where the form repeats it).
// person: true = the form belongs to one person (its file name says _you or _spouse).
const full_ = n => n.startsWith('form1[0].') ? n : T + n   // a few forms name their root form1[0] instead of topmostSubform[0]
const H = (name, ssn) => ({ name: full_(name), ssn: Array.isArray(ssn) ? ssn.map(full_) : full_(ssn) })
export const HEADERS = {
  'f1040s1-2025': [H('Page1[0].f1_01[0]', 'Page1[0].f1_02[0]')],
  'f1040s1a-2025': [H('form1[0].Page1[0].f1_01[0]', 'form1[0].Page1[0].f1_02[0]')],
  'f1040s2-2025': [H('form1[0].Page1[0].f1_01[0]', 'form1[0].Page1[0].f1_02[0]')],
  'f1040s3-2025': [H('Page1[0].f1_01[0]', 'Page1[0].f1_02[0]')],
  'f1040sa-2025': [H('form1[0].Page1[0].f1_1[0]', 'form1[0].Page1[0].f1_2[0]')],
  'f1040sb-2025': [H('Page1[0].f1_01[0]', 'Page1[0].f1_02[0]')],
  'f1040sd-2025': [H('Page1[0].f1_1[0]', 'Page1[0].f1_2[0]')],
  'f1040s8812-2025': [H('Page1[0].f1_1[0]', 'Page1[0].f1_2[0]')],
  'f1040sse-2025': [H('Page1[0].f1_1[0]', 'Page1[0].f1_2[0]')],
  'f8606-2025': [H('Page1[0].f1_01[0]', 'Page1[0].f1_02[0]')],
  'f8889-2025': [H('Page1[0].f1_1[0]', 'Page1[0].f1_2[0]')],
  'f8959-2025': [H('Page1[0].f1_1[0]', 'Page1[0].f1_2[0]')],
  'f8960-2025': [H('Page1[0].f1_1[0]', 'Page1[0].f1_2[0]')],
  'f6251-2025': [H('Page1[0].f1_1[0]', 'Page1[0].f1_2[0]')],
  'f8995-2025': [H('Page1[0].f1_01[0]', 'Page1[0].f1_02[0]')],
  'f2441-2025': [H('Page1[0].f1_1[0]', 'Page1[0].f1_2[0]')],
  'f8949-2025': [H('Page1[0].f1_01[0]', 'Page1[0].f1_02[0]'), H('Page2[0].f2_01[0]', 'Page2[0].f2_02[0]')],
  'f8863-2025': [H('Page1[0].f1_1[0]', ['Page1[0].SocialSecurity[0].f1_2[0]', 'Page1[0].SocialSecurity[0].f1_3[0]', 'Page1[0].SocialSecurity[0].f1_4[0]']),
    H('Page2[0].f2_1[0]', ['Page2[0].SSN[0].f2_2[0]', 'Page2[0].SSN[0].f2_3[0]', 'Page2[0].SSN[0].f2_4[0]'])],
}
const PER_PERSON = new Set(['f1040sse-2025', 'f8606-2025', 'f8889-2025'])
// Still blank after this step: listed for the filer, never filled here.
const STILL_YOURS = {
  'f1040-2025': 'Signatures and dates, the dependents\' check boxes (lived with you, student or disabled, which credit), the presidential campaign boxes, third-party designee and preparer sections',
  'f2441-2025': 'Line 1 (care providers: names, addresses, ID numbers) and line 2 (qualifying persons\' names and SSNs)',
  'f8863-2025': 'Lines 20 and 21 (each student\'s name and SSN) and line 22 (school names and addresses, school EINs)',
  'f8995-2025': 'Line 1 business names and their taxpayer ID numbers',
}

/** Which blank IRS form a draft file is, and whose it is. f8606_spouse_2025.pdf -> {doc:'f8606-2025', person:'spouse'} */
export function draftKind(file) {
  const m = /^(f[0-9a-z]+?)(?:_([a-z0-9]+))?_2025\.pdf$/.exec(file)
  if (!m) return null
  const doc = `${m[1]}-2025`
  return { doc, person: PER_PERSON.has(doc) && m[2]?.startsWith('spouse') ? 'spouse' : 'you' }
}

// ---------- Checking what the filer typed ----------
const digits = s => String(s ?? '').replace(/[\s-]/g, '')
/** An SSN or ITIN: 9 digits, in the ranges the SSA and IRS issue. Returns a reason or null. */
export function badTaxId(v) {
  const d = digits(v)
  if (!/^\d{9}$/.test(d)) return 'needs 9 digits'
  const area = +d.slice(0, 3), group = +d.slice(3, 5), serial = +d.slice(5)
  if (d[0] === '9') {   // ITIN: 9XX-[50-65, 70-88, 90-92, 94-99]-XXXX
    return (group >= 50 && group <= 65) || (group >= 70 && group <= 88) || (group >= 90 && group <= 92) || group >= 94 ? null : 'starts with 9 but is not a valid ITIN'
  }
  if (area === 0 || area === 666 || group === 0 || serial === 0) return 'is not a number the Social Security Administration issues'
  return null
}
/** ABA routing number: 9 digits, starting 01-12 or 21-32 (IRS rule for direct deposit), and the checksum. */
export function badRouting(v) {
  const d = digits(v)
  if (!/^\d{9}$/.test(d)) return 'needs 9 digits'
  const p = +d.slice(0, 2)
  if (!((p >= 1 && p <= 12) || (p >= 21 && p <= 32))) return 'must start with 01 through 12 or 21 through 32'
  const n = [...d].map(Number)
  if ((3 * (n[0] + n[3] + n[6]) + 7 * (n[1] + n[4] + n[7]) + (n[2] + n[5] + n[8])) % 10) return 'fails the routing number check digit: re-read it from a check or your bank'
  return null
}
export const badAccount = v => /^[A-Za-z0-9-]{1,17}$/.test(String(v ?? '').trim()) ? null : 'up to 17 letters, numbers or hyphens'
const STATES = new Set('AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY AS GU MP PR VI AA AE AP'.split(' '))
const NAME = /^[A-Za-z][A-Za-z .'\-]{0,34}$/

/** Check one submission. Returns { errors: {field: reason}, value } where value is the cleaned data. */
export function checkSubmission(form, need) {
  const e = {}; const g = k => String(form[k] ?? '').trim()
  const name = (k, req = true) => { const v = g(k); if (!v) { if (req) e[k] = 'required'; return '' } if (!NAME.test(v)) e[k] = 'letters, spaces, hyphens and apostrophes only (35 at most)'; return v }
  const tin = (k, req = true) => {
    const v = g(k); if (!v && !req) return ''
    const why = badTaxId(v); if (why) { e[k] = why; return '' }
    if (digits(v) !== digits(g(k + '_again'))) { e[k + '_again'] = 'does not match'; return '' }
    return digits(v)
  }
  const person = who => ({ first: name(`${who}_first`), last: name(`${who}_last`), ssn: tin(`${who}_ssn`),
    occupation: (v => { if (v && !/^[A-Za-z0-9 .,&'/-]{1,30}$/.test(v)) e[`${who}_occupation`] = '30 letters or numbers at most'; return v })(g(`${who}_occupation`)),
    ipPin: (v => { if (v && !/^\d{6}$/.test(v)) e[`${who}_ippin`] = '6 digits'; return v })(digits(g(`${who}_ippin`))) })
  const value = { you: person('you') }
  if (need.spouse) value.spouse = person('spouse')
  const foreign = !!g('country')
  value.address = { street: g('street'), apt: g('apt'), city: g('city'), state: g('state').toUpperCase(), zip: g('zip'), country: g('country'), province: g('province'), postal: g('postal') }
  const A = value.address
  if (!/^[A-Za-z0-9 .,#'/-]{1,40}$/.test(A.street)) e.street = A.street ? '40 letters or numbers at most' : 'required'
  if (A.apt && !/^[A-Za-z0-9 #-]{1,8}$/.test(A.apt)) e.apt = '8 characters at most'
  if (!/^[A-Za-z .'-]{1,30}$/.test(A.city)) e.city = A.city ? 'letters only, 30 at most' : 'required'
  if (!foreign) {
    if (!STATES.has(A.state)) e.state = 'two-letter state code (APO/FPO: AA, AE or AP)'
    if (!/^\d{5}(-?\d{4})?$/.test(A.zip)) e.zip = '5 or 9 digits'
  } else {
    if (!/^[A-Za-z .'-]{2,30}$/.test(A.country)) e.country = 'country name'
    if (A.province && !/^[A-Za-z0-9 .'-]{1,30}$/.test(A.province)) e.province = '30 characters at most'
    if (A.postal && !/^[A-Za-z0-9 -]{1,12}$/.test(A.postal)) e.postal = '12 characters at most'
    if (A.state || A.zip) e.country = 'leave state and ZIP empty for a foreign address'
  }
  value.dependents = need.dependents.map((d, i) => ({ first: name(`dep${i}_first`), last: name(`dep${i}_last`), ssn: tin(`dep${i}_ssn`),
    relationship: (v => { if (!/^[A-Za-z -]{2,20}$/.test(v)) e[`dep${i}_rel`] = v ? 'letters only, 20 at most' : 'required'; return v })(g(`dep${i}_rel`)) }))
  if (need.hohChild) value.hohChildName = (v => { if (v && !/^[A-Za-z .'-]{1,40}$/.test(v)) e.hoh_child = 'letters only'; return v })(g('hoh_child'))
  if (need.refund) {   // optional: line 24 is the filer's to finish, so a refund isn't known yet
    const r = digits(g('routing')), a = g('account')
    if (r || a || g('routing_again') || g('account_again')) {
      const wr = badRouting(r); if (wr) e.routing = wr
      else if (r !== digits(g('routing_again'))) e.routing_again = 'does not match'
      const wa = badAccount(a); if (wa) e.account = wa
      else if (a !== g('account_again')) e.account_again = 'does not match'
      if (!['checking', 'savings'].includes(g('acct_type'))) e.acct_type = 'pick one'
      value.bank = { routing: r, account: a, type: g('acct_type') }
    }
  }
  const ph = digits(g('phone')).replace(/[()+.]/g, '')
  if (ph && !/^\d{10,15}$/.test(ph)) e.phone = '10 to 15 digits'
  value.phone = ph
  const em = g('email'); if (em && !/^[^\s@<>"]{1,64}@[^\s@<>"]{1,190}\.[A-Za-z]{2,}$/.test(em)) e.email = 'not an email address'
  value.email = em
  return { errors: e, value }
}

// ---------- Filling ----------
const ssnDashed = d => `${d.slice(0, 3)}-${d.slice(3, 5)}-${d.slice(5)}`
const full = p => `${p.first} ${p.last}`
function namesOnReturn(v, status) {
  if (status !== 'mfj' || !v.spouse) return full(v.you)
  return v.you.last.toLowerCase() === v.spouse.last.toLowerCase() ? `${v.you.first} & ${v.spouse.first} ${v.you.last}` : `${full(v.you)} & ${full(v.spouse)}`
}

/** Put the identity values into one draft PDF. Returns the labels of what went in (never the values). */
export async function fillIdentity(bytes, kind, v, need) {
  const pdf = await PDFDocument.load(bytes)
  const f = pdf.getForm(); const done = []
  const put = (field, text, label) => { if (!text) return; const tf = f.getTextField(field); const max = tf.getMaxLength(); tf.setText(max ? String(text).slice(0, max) : String(text)); if (label) done.push(label) }
  if (kind.doc === 'f1040-2025') {
    const M = F1040
    put(M.you.first, v.you.first, 'your first name'); put(M.you.last, v.you.last, 'your last name'); put(M.you.ssn, v.you.ssn, 'your SSN')
    if (v.spouse) {
      if (need.status === 'mfj') { put(M.spouse.first, v.spouse.first, 'spouse\'s first name'); put(M.spouse.last, v.spouse.last, 'spouse\'s last name') }
      if (need.status === 'mfs') put(M.mfsSpouseName, full(v.spouse), 'spouse\'s name (married filing separately)')
      put(M.spouse.ssn, v.spouse.ssn, 'spouse\'s SSN')
    }
    const A = v.address
    put(M.address.street, A.street, 'street address'); put(M.address.apt, A.apt, 'apartment'); put(M.address.city, A.city, 'city')
    put(M.address.state, A.state, 'state'); put(M.address.zip, A.zip.replace(/^(\d{5})-?(\d{4})$/, '$1-$2'), 'ZIP code')
    put(M.address.country, A.country, 'foreign country'); put(M.address.province, A.province, 'foreign province'); put(M.address.postal, A.postal, 'foreign postal code')
    f.getCheckBox(M.status[need.status]).check(); done.push('filing status box')
    if (v.hohChildName) put(M.hohChildName, v.hohChildName, 'qualifying child\'s name (HOH or QSS)')
    v.dependents.slice(0, 4).forEach((d, i) => {
      const D = M.dependent(i)
      put(D.first, d.first, `dependent ${i + 1} first name`); put(D.last, d.last, `dependent ${i + 1} last name`)
      put(D.ssn, d.ssn, `dependent ${i + 1} SSN`); put(D.relationship, d.relationship, `dependent ${i + 1} relationship`)
    })
    if (v.dependents.length > 4) { f.getCheckBox(M.moreThanFour).check(); done.push('more than four dependents box') }
    if (v.bank) {
      put(M.bank.routing, v.bank.routing, 'refund routing number'); put(M.bank.account, v.bank.account, 'refund account number')
      f.getCheckBox(v.bank.type === 'savings' ? M.bank.savings : M.bank.checking).check(); done.push('account type box')
    }
    for (const who of ['you', 'spouse']) if (v[who]) {
      put(M.occupation[who], v[who].occupation, `${who === 'you' ? 'your' : 'spouse\'s'} occupation`)
      put(M.ipPin[who], v[who].ipPin, `${who === 'you' ? 'your' : 'spouse\'s'} IP PIN`)
    }
    put(M.phone, v.phone, 'phone'); put(M.email, v.email, 'email')
  } else if (HEADERS[kind.doc]) {
    const p = kind.person === 'spouse' && v.spouse ? v.spouse : v.you
    const name = PER_PERSON.has(kind.doc) ? full(p) : namesOnReturn(v, need.status)
    const ssn = PER_PERSON.has(kind.doc) ? p.ssn : v.you.ssn
    for (const h of HEADERS[kind.doc]) {
      put(h.name, name)
      if (Array.isArray(h.ssn)) h.ssn.forEach((fld, i) => put(fld, [ssn.slice(0, 3), ssn.slice(3, 5), ssn.slice(5)][i]))
      else put(h.ssn, ssnDashed(ssn))
    }
    done.push(PER_PERSON.has(kind.doc) ? `${kind.person === 'spouse' ? 'spouse\'s' : 'your'} name and SSN at the top` : 'name(s) and SSN at the top')
  }
  return { bytes: await pdf.save(), done }
}

/** Every field this step may write in a given form (used to check that nothing else changed). */
export function identityFieldNames(doc) {
  if (doc === 'f1040-2025') {
    const M = F1040; const s = new Set()
    const add = o => Object.values(o).forEach(x => typeof x === 'string' ? s.add(x) : typeof x === 'object' && add(x))
    add({ ...M, dependent: undefined }); for (let i = 0; i < 4; i++) add(M.dependent(i))
    return s
  }
  return new Set((HEADERS[doc] || []).flatMap(h => [h.name, ...[h.ssn].flat()]))
}

// ---------- What the page needs to ask ----------
async function whatToAsk(receipt) {
  const E = await import('./engine.mjs?year=2025')
  const inputs = receipt.inputs; const out = E.evaluate(inputs)
  const deps = (out.family?.dependents || []).filter(d => d.dependent_ === true)
    .map(d => ({ hint: inputs.dependents?.[d.dependent]?.name || `dependent ${d.dependent + 1}`, relationship: inputs.dependents?.[d.dependent]?.relationship || '' }))
  return { status: inputs.filingStatus, spouse: ['mfj', 'mfs'].includes(inputs.filingStatus), dependents: deps, refund: true, hohChild: ['hoh', 'qss'].includes(inputs.filingStatus) }
}

// ---------- The page ----------
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
const REL = { child: 'Son or daughter', grandchild: 'Grandchild', sibling: 'Brother or sister', niece_nephew: 'Niece or nephew', parent: 'Parent', other_relative: '', household_member: '' }
function page({ need, nonce, errors = {}, values = {}, forms }) {
  const v = k => esc(values[k] ?? '')
  const err = k => errors[k] ? `<span class="err">${esc(errors[k])}</span>` : ''
  const inp = (k, label, { type = 'text', ac = 'off', hint = '', size, req = true } = {}) =>
    `<label>${esc(label)}${req ? '' : ' <i>(optional)</i>'}${hint ? ` <small>${esc(hint)}</small>` : ''}<input name="${k}" type="${type}" autocomplete="${ac}" spellcheck="false" ${size ? `size="${size}"` : ''} value="${type === 'password' ? '' : v(k)}">${err(k)}</label>`
  const secret = (k, label) => inp(k, label, { type: 'password', hint: '9 digits' }) + inp(k + '_again', `${label} again`, { type: 'password' })
  const person = (who, title) => `<fieldset><legend>${title}</legend>${inp(`${who}_first`, 'First name and middle initial', { ac: who === 'you' ? 'given-name' : 'off' })}${inp(`${who}_last`, 'Last name', { ac: who === 'you' ? 'family-name' : 'off' })}${secret(`${who}_ssn`, 'SSN or ITIN')}${inp(`${who}_occupation`, 'Occupation', { req: false })}${inp(`${who}_ippin`, 'Identity Protection PIN', { req: false, hint: 'six digits, only if you have one. Use the number for the year you are filing in; it changes every January. The IRS never calls, texts or emails to ask for it' })}</fieldset>`
  const errCount = Object.keys(errors).length
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta name="referrer" content="no-referrer"><title>Add your details to your tax forms</title>
<style>body{font:16px/1.45 system-ui,sans-serif;max-width:44rem;margin:2rem auto;padding:0 1rem;color:#1b1b1b}fieldset{border:1px solid #ccc;border-radius:8px;margin:1rem 0;padding:.5rem 1rem 1rem}legend{font-weight:600}label{display:block;margin:.6rem 0}input[type=text],input[type=password],input[type=email],input[type=tel]{display:block;width:100%;max-width:24rem;padding:.4rem;font:inherit;border:1px solid #999;border-radius:4px}small,i{color:#555}.err{display:block;color:#b00020}.box{background:#f3f6f9;border-radius:8px;padding:.8rem 1rem}.bad{background:#fdecea}button{font:inherit;padding:.6rem 1.2rem;border-radius:6px;border:0;background:#1d4ed8;color:#fff}</style></head><body>
<h1>Add your details to your tax forms</h1>
<div class="box"><b>This page runs on your own computer</b> (address 127.0.0.1). What you type goes straight into your PDF forms and nowhere else: not to the assistant, not to the chat, not to the internet. It is not saved anywhere except inside the finished forms. This page works once and closes after 15 minutes.</div>
${errCount ? `<p class="box bad">${errCount} item(s) need a fix. For safety, type the SSNs and bank numbers again.</p>` : ''}
<form method="post" autocomplete="off"><input type="hidden" name="nonce" value="${esc(nonce)}">
${person('you', 'You')}
${need.spouse ? person('spouse', need.status === 'mfs' ? 'Your spouse (married filing separately: name and SSN)' : 'Your spouse') : ''}
<fieldset><legend>Home address</legend>${inp('street', 'Number and street (or P.O. box)', { ac: 'address-line1' })}${inp('apt', 'Apartment number', { req: false })}${inp('city', 'City, town or post office', { ac: 'address-level2' })}${inp('state', 'State', { ac: 'address-level1', size: 2, hint: 'two letters' })}${inp('zip', 'ZIP code', { ac: 'postal-code' })}
<details><summary>Foreign address</summary>${inp('country', 'Country', { req: false, hint: 'leave state and ZIP empty' })}${inp('province', 'Province, state or county', { req: false })}${inp('postal', 'Postal code', { req: false })}</details></fieldset>
${need.hohChild ? `<fieldset><legend>Qualifying person</legend>${inp('hoh_child', 'Child\'s name, only if your qualifying person is a child who is not your dependent', { req: false })}</fieldset>` : ''}
${need.dependents.map((d, i) => `<fieldset><legend>Dependent ${i + 1}${d.hint ? ` (${esc(d.hint)})` : ''}</legend>${inp(`dep${i}_first`, 'First name')}${inp(`dep${i}_last`, 'Last name')}${secret(`dep${i}_ssn`, 'SSN, ITIN or ATIN')}${inp(`dep${i}_rel`, 'Relationship to you', { hint: REL[d.relationship] ? `for example "${REL[d.relationship]}"` : '' })}</fieldset>`).join('')}
${need.refund ? `<fieldset><legend>Refund by direct deposit <i>(optional)</i></legend><p><small>Only if you expect a refund and want it deposited; leave all four empty for a paper check. Copy the numbers from a check or your bank's app. A wrong number can send your refund to someone else, so you type each one twice.</small></p>${inp('routing', 'Routing number', { type: 'password', hint: '9 digits' })}${inp('routing_again', 'Routing number again', { type: 'password' })}${inp('account', 'Account number', { type: 'password' })}${inp('account_again', 'Account number again', { type: 'password' })}
<label><input type="radio" name="acct_type" value="checking" ${values.acct_type === 'checking' ? 'checked' : ''}> Checking</label><label><input type="radio" name="acct_type" value="savings" ${values.acct_type === 'savings' ? 'checked' : ''}> Savings</label>${err('acct_type')}</fieldset>` : ''}
<fieldset><legend>Contact (optional)</legend>${inp('phone', 'Phone', { type: 'tel', req: false })}${inp('email', 'Email', { type: 'email', req: false })}</fieldset>
<p><small>Goes into: ${esc(forms.join(', '))}. Your draft forms stay as they are; the finished copies go to a separate folder.</small></p>
<button type="submit">Add to my forms</button></form></body></html>`
}
const DONE_PAGE = '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Done</title></head><body style="font:16px system-ui;max-width:40rem;margin:3rem auto"><h1>Done</h1><p>Your details are in the finished forms. The assistant will only hear that they were added. You can close this tab.</p><p>Before you sign, open the forms and read the names, SSNs and bank numbers against your cards and bank records.</p></body></html>'

// ---------- The one-time local server ----------
let active = null   // one page at a time
export const identityStatus = () => active ? active.public() : { state: 'none', note: 'No identity page has been opened in this session.' }

/**
 * Open the page. folder = the drafts tax_fill_forms wrote; finalDir = a new, empty folder for the finished forms.
 * Returns { id, url, state, done } where done resolves with the public summary when the filer submits (or it ends).
 */
// The page lives on 127.0.0.1 of the machine running this server. In a cloud or remote session the filer's
// browser can't reach it, the link (with its secret) would only reach the model, and the likely fallback is an
// agent asking for SSNs in chat. So refuse there and say what to do instead.
export function remoteSession(env = process.env, platform = process.platform) {
  if (env.TAX_GUARD_LOCAL_BROWSER === '1') return null   // set by the filer on their own computer
  if (env.CLAUDE_CODE_REMOTE) return 'this is a Claude Code cloud session'
  if (env.CODESPACES || env.GITPOD_WORKSPACE_ID || env.CODEX_SANDBOX || env.CODEX_CLOUD) return 'this is a cloud workspace'
  if (env.SSH_CONNECTION || env.SSH_TTY) return 'this server runs over SSH on another machine'
  if (platform === 'linux' && !env.DISPLAY && !env.WAYLAND_DISPLAY) return 'this computer has no screen for a browser (a server or container)'
  return null
}
export const REMOTE_ADVICE = 'Names, SSNs, address and bank numbers must not go through the chat. Open the draft PDFs on your own computer and type them into the forms by hand (Adobe Reader, Preview or a browser\'s PDF viewer can fill them). If you are in fact on your own computer with a browser, set the environment variable TAX_GUARD_LOCAL_BROWSER=1 for this server and try again.'

export async function startIdentity({ folder, finalDir, allowSyncedFolder = false, timeoutMs = 15 * 60 * 1000, maxBadRequests = 25 } = {}) {
  const remote = remoteSession()
  if (remote) throw new Error(`The private identity page can't be used here: ${remote}, so your browser can't reach it. ${REMOTE_ADVICE}`)
  if (!path.isAbsolute(folder) || !path.isAbsolute(finalDir)) throw new Error('folder and finalDir must be absolute paths')
  const a = path.resolve(folder), b = path.resolve(finalDir)
  if (a === b || b.startsWith(a + path.sep) || a.startsWith(b + path.sep)) throw new Error('finalDir must be a separate folder, not the drafts folder or inside it, so the drafts the assistant may read never hold your SSN')
  if (active && active.state === 'waiting') throw new Error('An identity page is already open. Finish it, or wait for it to time out (tax_add_identity_status shows which).')
  const check = await verifyFilled(a)
  if (check.files.some(x => x.status !== 'unchanged') || !check.inputs_intact || !check.recompute.same_lines || check.pdfs_not_in_receipt.length)
    throw new Error('The draft folder does not match its receipt (run tax_verify_filled_forms for details). Fill the forms again with tax_fill_forms, then add identity.')
  const receipt = JSON.parse(fs.readFileSync(path.join(a, RECEIPT), 'utf8'))
  if (receipt.tax_year !== 2025) throw new Error('Identity filling covers the 2025 forms only')
  if (fs.existsSync(b) && fs.readdirSync(b).length) throw new Error(`finalDir ${b} is not empty: pick a new folder`)
  prepareOutDir(b, { allowSyncedFolder })
  const need = await whatToAsk(receipt)
  const pdfs = receipt.files.filter(x => x.file.endsWith('.pdf'))
  const unknown = pdfs.filter(x => !draftKind(x.file) || !(draftKind(x.file).doc === 'f1040-2025' || HEADERS[draftKind(x.file).doc]))
  if (unknown.length) throw new Error(`No identity map for: ${unknown.map(x => x.file).join(', ')}`)

  const token = crypto.randomBytes(32).toString('base64url')
  const id = crypto.randomUUID()
  const nonces = new Set()
  let bad = 0, resolveDone
  const done = new Promise(r => { resolveDone = r })
  const st = {
    id, state: 'waiting', folder: a, finalDir: b, opened_at: new Date().toISOString(), summary: null,
    public() {
      return { state: this.state, folder: this.folder, finalDir: this.finalDir, opened_at: this.opened_at, ...(this.summary || {}),
        note: { waiting: 'The page is open and waiting for the filer.', done: 'Identity details were added to the finished forms.', expired: 'The page timed out before the filer submitted; nothing was written. Open a new one.', closed: 'The page was closed before the filer submitted; nothing was written.', failed: 'Filling failed; nothing usable was written.' }[this.state] }
    },
  }
  active = st
  const server = http.createServer()
  const finish = state => { if (st.state !== 'waiting') return; st.state = state; clearTimeout(timer); server.close(); server.closeAllConnections?.(); resolveDone(st.public()) }
  st.close = () => finish('closed')
  const timer = setTimeout(() => finish('expired'), timeoutMs); timer.unref?.()
  const headers = { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store', Pragma: 'no-cache', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'DENY',
    'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'", 'Cross-Origin-Opener-Policy': 'same-origin', 'Cross-Origin-Resource-Policy': 'same-origin' }
  const send = (res, code, body) => { res.writeHead(code, headers); res.end(body) }
  const refuse = (res, code, msg) => { if (++bad >= maxBadRequests) setImmediate(() => finish('closed')); send(res, code, `<!doctype html><title>${code}</title><p>${esc(msg)}</p>`) }
  const forms = [...new Set(pdfs.map(x => ({ 'f1040-2025': 'Form 1040' }[draftKind(x.file).doc] || draftKind(x.file).doc.replace('-2025', '').replace(/^f1040s/, 'Schedule ').replace(/^f/, 'Form '))))]
  const freshPage = (res, code, extra = {}) => { const nonce = crypto.randomBytes(18).toString('base64url'); nonces.add(nonce); send(res, code, page({ need, nonce, forms, ...extra })) }

  server.on('request', (req, res) => {
    const port = server.address().port
    const host = req.headers.host
    if (host !== `127.0.0.1:${port}` && host !== `localhost:${port}`) return refuse(res, 421, 'Wrong address')
    const url = new URL(req.url, `http://127.0.0.1:${port}`)
    if (url.pathname !== `/${token}` || url.search) return refuse(res, 404, 'Not found')
    if (st.state !== 'waiting') return send(res, 410, '<!doctype html><p>This page has closed.</p>')
    if (req.method === 'GET') return freshPage(res, 200)
    if (req.method !== 'POST') return refuse(res, 405, 'Not allowed')
    const origin = req.headers.origin
    // Browsers always send Origin on a form post; a post without one came from a script, not this page.
    // (A script can fake the header too, so this stops casual posts only; the one-time code and token still apply.)
    if (!origin || (origin !== `http://127.0.0.1:${port}` && origin !== `http://localhost:${port}`)) return refuse(res, 403, 'Refused: the form must be sent from this page')
    if (req.headers['sec-fetch-site'] && !['same-origin', 'none'].includes(req.headers['sec-fetch-site'])) return refuse(res, 403, 'Refused: the form must be sent from this page')
    if (!String(req.headers['content-type'] || '').startsWith('application/x-www-form-urlencoded')) return refuse(res, 415, 'Refused')
    let body = ''; let size = 0
    req.on('data', c => { size += c.length; if (size > 32768) { req.destroy(); return } body += c })
    req.on('end', async () => {
      if (size > 32768) return
      const form = Object.fromEntries(new URLSearchParams(body)); body = ''
      if (!nonces.has(form.nonce)) return refuse(res, 403, 'This form has expired. Reload the page.')
      nonces.delete(form.nonce)
      const { errors, value } = checkSubmission(form, need)
      if (Object.keys(errors).length) {
        const keep = Object.fromEntries(Object.entries(form).filter(([k]) => !/ssn|routing|account|ippin|nonce/.test(k)))
        return freshPage(res, 400, { errors, values: keep })
      }
      try {
        st.state = 'filling'
        const out = []
        for (const x of pdfs) {
          const bytes = fs.readFileSync(path.join(a, x.file))
          if (sha256(bytes) !== x.sha256) throw new Error(`${x.file} changed after the page opened`)
          const r = await fillIdentity(bytes, draftKind(x.file), value, need)
          out.push({ file: x.file, bytes: r.bytes, done: r.done })
        }
        for (const o of out) writePrivate(path.join(b, o.file), o.bytes)
        const explain = path.join(a, 'how_each_line_was_figured.md')
        if (fs.existsSync(explain)) writePrivate(path.join(b, 'how_each_line_was_figured.md'), fs.readFileSync(explain))
        const added = Object.fromEntries(out.map(o => [o.file, o.done]))
        const still = [...new Set(pdfs.map(x => STILL_YOURS[draftKind(x.file).doc]).filter(Boolean))]
        if (!value.bank) still.push('Direct deposit (left empty on the page)')
        const rec = {
          what: 'Finished forms: the drafts in drafts_folder plus names, SSNs, address and bank details typed on the private local page. This receipt records only WHICH boxes were filled, never their values or any fingerprint of them. tax_verify_filled_forms on this folder checks that every other box still matches the drafts.',
          made_at: new Date().toISOString(), drafts_folder: a, drafts_receipt_sha256: sha256(fs.readFileSync(path.join(a, RECEIPT))),
          filing_status: need.status, dependents_filled: value.dependents.length, direct_deposit: !!value.bank,
          forms: out.map(o => ({ file: o.file, identity_filled: o.done })), still_for_you: still,
        }
        writePrivate(path.join(b, IDENTITY_RECEIPT), JSON.stringify(rec, null, 1))
        st.summary = { forms_written: out.map(o => o.file), identity_added: added, still_for_you: still, dependents_filled: value.dependents.length, direct_deposit: !!value.bank }
        for (const k of Object.keys(value)) value[k] = null   // drop references; JavaScript can't wipe strings, but nothing keeps them now
        send(res, 200, DONE_PAGE); st.state = 'waiting'; finish('done')
      } catch (e) {
        st.state = 'waiting'; st.summary = { error: e.message.replace(/\d{9}|\d{3}-\d{2}-\d{4}/g, '[number]') }
        send(res, 500, '<!doctype html><p>Filling failed. Nothing usable was written; the assistant can open a new page.</p>'); finish('failed')
      }
    })
  })
  await new Promise((res, rej) => { server.once('error', rej); server.listen(0, '127.0.0.1', res) })
  st.url = `http://127.0.0.1:${server.address().port}/${token}`
  return { id, url: st.url, state: st.public(), done, close: () => st.close() }
}

/** Check a finished folder: drafts still match their receipt, and every box other than identity boxes matches the drafts. */
export async function verifyFinal(dir) {
  const rec = JSON.parse(fs.readFileSync(path.join(dir, IDENTITY_RECEIPT), 'utf8'))
  const drafts = await verifyFilled(rec.drafts_folder)
  const draftsReceiptSame = fs.existsSync(path.join(rec.drafts_folder, RECEIPT)) && sha256(fs.readFileSync(path.join(rec.drafts_folder, RECEIPT))) === rec.drafts_receipt_sha256
  const files = []
  for (const fm of rec.forms) {
    const fp = path.join(dir, fm.file), dp = path.join(rec.drafts_folder, fm.file)
    if (!fs.existsSync(fp)) { files.push({ file: fm.file, status: 'missing' }); continue }
    const kind = draftKind(fm.file); const allowed = identityFieldNames(kind.doc)
    const [fin, dra] = await Promise.all([PDFDocument.load(fs.readFileSync(fp)), PDFDocument.load(fs.readFileSync(dp))])
    const val = (form, name) => { const fl = form.getFieldMaybe?.(name) ?? form.getFields().find(x => x.getName() === name); if (!fl) return undefined; return fl.isChecked ? fl.isChecked() : fl.getText ? (fl.getText() ?? '') : undefined }
    const changed = []; const ff = fin.getForm(), df = dra.getForm()
    const names = new Set([...ff.getFields(), ...df.getFields()].map(x => x.getName()))
    for (const n of names) if (!allowed.has(n) && val(ff, n) !== val(df, n)) changed.push(n.replace(T, ''))
    files.push({ file: fm.file, status: changed.length ? 'OTHER BOXES CHANGED since the drafts' : 'matches the drafts outside the identity boxes', ...(changed.length ? { changed_boxes: changed } : {}) })
  }
  const ok = files.every(x => x.status.startsWith('matches')) && draftsReceiptSame && drafts.verdict.startsWith('Matches')
  return {
    verdict: ok ? 'The finished forms match the drafts in every box except the identity boxes, and the drafts match their receipt.' : 'Does NOT match: see files and drafts.',
    files, drafts: { verdict: drafts.verdict, receipt_unchanged: draftsReceiptSame }, identity_filled: rec.forms.map(f => ({ file: f.file, boxes: f.identity_filled })),
    limits: 'This compares form boxes only (it lists box names, never their contents). It cannot tell whether the names and numbers typed on the page are right: read them against your cards before signing.',
  }
}
