// Where each number came from, and whether it changed after it was read.
//
// When tax_import_forms reads an issuer's data file it seals each item: an HMAC of the item's
// values under a key that exists only in this server process's memory (never written to disk,
// never shown). The assistant can pass the seals along, but can't make a valid seal for numbers
// it typed or changed. At fill time each item is reported as one of:
//   - read from an issuer file, unchanged since
//   - read from an issuer file, CHANGED after it was read
//   - sealed in an earlier session (the key is gone, so it can't be checked)
//   - typed in (no file behind it)
// This is evidence for the filer, not proof for anyone else: whoever controls the computer can
// edit the receipt afterward. See tax_verify_filled_forms for the after-the-fact check.

import crypto from 'node:crypto'

export const TOOL = { name: 'tax-guard', version: '0.25.0' }

const KEY = crypto.randomBytes(32)
export const SESSION = crypto.createHash('sha256').update(KEY).digest('hex').slice(0, 12)   // names the key without revealing it

export const canonical = v => Array.isArray(v) ? `[${v.map(canonical).join(',')}]`
  : v && typeof v === 'object' ? `{${Object.keys(v).sort().filter(k => v[k] !== undefined).map(k => `${JSON.stringify(k)}:${canonical(v[k])}`).join(',')}}`
  : JSON.stringify(v)
export const sha256 = data => crypto.createHash('sha256').update(data).digest('hex')
const mac = (how, file, item) => crypto.createHmac('sha256', KEY).update(canonical({ how, file, item })).digest('hex')

const GROUPS = ['w2s', 'interest', 'dividends', 'sales', 'retirement', 'socialSecurity', 'nec', 'businesses', 'mortgages', 'vehicleLoans']
const at = (input, where) => { const m = where.match(/^(\w+)\[(\d+)\]$/); return m ? input[m[1]]?.[Number(m[2])] : undefined }

/** Seals for the items an importer produced: [{where, how, file}] -> [{where, how, file, session, seal}] */
export function seal(input, items) {
  return items.filter(s => at(input, s.where) !== undefined)
    .map(s => ({ where: s.where, how: s.how, file: s.file, session: SESSION, seal: mac(s.how, s.file, at(input, s.where)) }))
}

/** One line per input item: where its numbers came from, and whether they changed since. */
export function trace(input, sources = []) {
  const byWhere = new Map(sources.map(s => [s.where, s]))
  const out = []
  for (const g of GROUPS) (input[g] || []).forEach((item, i) => {
    const where = `${g}[${i}]`, s = byWhere.get(where)
    if (!s) return out.push({ where, source: 'typed in', status: 'no source file: read from paper, a picture, or the filer\'s words' })
    const base = { where, source: s.how, file: s.file }
    if (!s.seal) return out.push({ ...base, status: 'source named but not sealed: can\'t check it' })
    if (s.session !== SESSION) return out.push({ ...base, status: 'sealed in an earlier session: can\'t check it now (re-import to check)' })
    const ok = /^[0-9a-f]{64}$/.test(s.seal) && crypto.timingSafeEqual(Buffer.from(s.seal, 'hex'), Buffer.from(mac(s.how, s.file, item), 'hex'))
    out.push({ ...base, status: ok ? 'unchanged since it was read' : 'CHANGED after it was read from the file' })
  })
  return out
}

export const changedAfterImport = t => t.filter(x => x.status.startsWith('CHANGED'))
