// The out-of-date warning: off while the check is recent, on after 60 days or once an expected IRS release date passes.
import { freshness, RULES_CHECKED, PENDING_IRS, STALE_AFTER_DAYS } from '../mcp/freshness.mjs'
let fail = 0, n = 0
const ok = (c, m) => { n++; if (!c) { fail++; console.log('FAIL', m) } }
const at = (d, k = 0) => new Date(new Date(d + 'T12:00:00Z').getTime() + k * 86400000)
ok(freshness(at(RULES_CHECKED)) === null, 'no warning on the day of the check')
const first = PENDING_IRS.map(p => p.after).sort()[0]
const quiet = Math.min(STALE_AFTER_DAYS, Math.floor((new Date(first) - new Date(RULES_CHECKED)) / 86400000) - 1)
ok(freshness(at(RULES_CHECKED, quiet)) === null, `no warning ${quiet} days later`)
const w = freshness(at(first, 1))
ok(w && w.likely_newer_irs_documents.length >= 1 && /newer documents/.test(w.warning), 'warning once an expected IRS release date passes')
const old = freshness(at(RULES_CHECKED, STALE_AFTER_DAYS + 1))
ok(old && old.days_old === STALE_AFTER_DAYS + 1, 'warning after the age limit')
ok(PENDING_IRS.every(p => p.after > RULES_CHECKED), 'every pending release is after the check date (remove ones a release includes)')
console.log(`freshness: ${n - fail}/${n} pass`)
if (fail) process.exit(1)
