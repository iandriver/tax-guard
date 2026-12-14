// The filer confirms the yes/no answers themselves, on a private page on their own computer.
//
// Why: questions like "do you have any other income?" decide whether the return is complete, and an assistant
// could answer them itself. Instructions say not to; this makes it structural. Before the forms are filled, the
// filer sees every yes/no answer (and the filing status, and any unusual number marked as confirmed) in plain
// words on a 127.0.0.1 page and ticks each one, or says which are wrong. Only that page can produce the
// confirmation the form filler asks for: it is an HMAC with a key that exists only in this server's memory,
// over the exact answers shown, so changing any answer afterwards voids it.
//
// Same protections as the identity page (one-time link with 32 random bytes, Host and Origin checks, one-time
// form code, 15 minutes, single use, refuses cloud and remote sessions). Limit: a program running as the filer
// on this computer can still fetch and post the page itself; this stops an assistant from answering in chat,
// not malware.
import http from 'node:http'
import crypto from 'node:crypto'
import { remoteSession, REMOTE_ADVICE } from './identity.mjs'

const KEY = crypto.randomBytes(32)   // per process: a confirmation is valid only in the session that made it
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
let active = null

/** Every judgment the filer made: filing status, each yes/no anywhere in the input, and unusual numbers marked confirmed. */
export function answersToConfirm(input, describe = () => null) {
  const items = [{ path: 'filingStatus', value: input.filingStatus, text: 'Filing status', show: { single: 'Single', mfj: 'Married filing jointly', mfs: 'Married filing separately', hoh: 'Head of household', qss: 'Qualifying surviving spouse' }[input.filingStatus] ?? String(input.filingStatus) }]
  const walk = (v, p) => {
    if (Array.isArray(v)) return v.forEach((x, i) => walk(x, `${p}[${i}]`))
    if (v && typeof v === 'object') return Object.entries(v).forEach(([k, x]) => walk(x, p ? `${p}.${k}` : k))
    if (typeof v === 'boolean') items.push({ path: p, value: v, text: describe(p) || p, show: v ? 'Yes' : 'No' })
  }
  for (const [k, v] of Object.entries(input)) if (!['sources', 'confirmedUnusual', 'filingStatus', 'taxYear', 'outDir', 'allowSyncedFolder'].includes(k)) walk(v, k)
  for (const id of input.confirmedUnusual || []) items.push({ path: `confirmedUnusual:${id}`, value: true, text: `You checked this number against your paper form: ${id}`, show: 'Checked' })
  return items
}
const canon = items => JSON.stringify(items.map(i => [i.path, i.value]))
export const confirmationFor = items => crypto.createHmac('sha256', KEY).update(canon(items)).digest('base64url')
/** null when the confirmation matches these answers, else why not. */
export function checkConfirmation(input, confirmation, describe) {
  if (!confirmation) return 'the filer has not confirmed the answers (run tax_confirm_answers first)'
  const want = confirmationFor(answersToConfirm(input, describe))
  const h = x => crypto.createHash('sha256').update(String(x)).digest()
  return crypto.timingSafeEqual(h(want), h(confirmation))
    ? null : 'the answers changed since the filer confirmed them, or the confirmation is from another session: run tax_confirm_answers again'
}

function page({ items, nonce, error }) {
  const rows = items.map((it, i) => `<tr><td>${esc(it.text)}</td><td class="v">${esc(it.show)}</td><td><label><input type="radio" name="a${i}" value="ok" required> Right</label> <label><input type="radio" name="a${i}" value="wrong"> Wrong</label></td></tr>`).join('')
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta name="referrer" content="no-referrer"><title>Check your answers</title>
<style>body{font:16px/1.45 system-ui,sans-serif;max-width:52rem;margin:2rem auto;padding:0 1rem;color:#1b1b1b}table{border-collapse:collapse;width:100%}td{border-top:1px solid #ddd;padding:.5rem;vertical-align:top}td.v{font-weight:600;white-space:nowrap}.box{background:#f4f6f8;border-radius:8px;padding:.75rem 1rem}.err{color:#b00020;font-weight:600}button{font:inherit;padding:.5rem 1.2rem;margin-top:1rem}</style></head><body>
<h1>Check your answers before your forms are filled</h1>
<div class="box">These are the answers your assistant used. <b>Each one changes your tax.</b> Mark each <i>Right</i> only if it's true for you. If any is wrong, mark it <i>Wrong</i>: nothing will be filled, and your assistant will be told which ones to ask you about again. This page runs on your own computer (127.0.0.1).</div>
${error ? `<p class="err">${esc(error)}</p>` : ''}
<form method="post"><input type="hidden" name="nonce" value="${esc(nonce)}"><table>${rows}</table><button type="submit">Send</button></form></body></html>`
}

export const confirmStatus = () => active ? active.public() : { state: 'none', note: 'No answer check has been opened in this session.' }

export async function startConfirm(input, { describe, timeoutMs = 15 * 60 * 1000, maxBadRequests = 25 } = {}) {
  const remote = remoteSession()
  if (remote) throw new Error(`The answer check page can't be used here: ${remote}, so your browser can't reach it. Go through each answer with the filer in plain words instead; the filled forms will list every answer on the "how each line was figured" page for the filer to check before signing. (${REMOTE_ADVICE.split('. ').slice(-1)[0]})`)
  if (active?.state === 'waiting') throw new Error('An answer check page is already open. Finish it, or wait for it to time out (tax_confirm_answers_status).')
  const items = answersToConfirm(input, describe)
  const token = crypto.randomBytes(32).toString('base64url'), nonces = new Set()
  let bad = 0
  const st = {
    state: 'waiting', opened_at: new Date().toISOString(), result: null,
    public() { return { state: this.state, opened_at: this.opened_at, ...(this.result || {}),
      note: { waiting: 'The page is open and waiting for the filer.', confirmed: 'The filer confirmed every answer. Pass answers_confirmation to tax_fill_forms with the same input.', rejected: 'The filer marked some answers wrong: ask about those again, then open a new check.', expired: 'The page timed out; nothing was confirmed.', closed: 'The page closed; nothing was confirmed.' }[this.state] } },
  }
  active = st
  const server = http.createServer()
  const finish = state => { if (st.state !== 'waiting') return; st.state = state; clearTimeout(timer); server.close(); server.closeAllConnections?.() }
  const timer = setTimeout(() => finish('expired'), timeoutMs); timer.unref?.()
  const headers = { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'DENY',
    'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'", 'Cross-Origin-Opener-Policy': 'same-origin', 'Cross-Origin-Resource-Policy': 'same-origin' }
  const send = (res, code, body) => { res.writeHead(code, headers); res.end(body) }
  const refuse = (res, code, msg) => { if (++bad >= maxBadRequests) setImmediate(() => finish('closed')); send(res, code, `<!doctype html><title>${code}</title><p>${esc(msg)}</p>`) }
  const fresh = (res, code, error) => { const nonce = crypto.randomBytes(18).toString('base64url'); nonces.add(nonce); send(res, code, page({ items, nonce, error })) }
  server.on('request', (req, res) => {
    const port = server.address().port
    if (req.headers.host !== `127.0.0.1:${port}` && req.headers.host !== `localhost:${port}`) return refuse(res, 421, 'Wrong address')
    const url = new URL(req.url, `http://127.0.0.1:${port}`)
    if (url.pathname !== `/${token}` || url.search) return refuse(res, 404, 'Not found')
    if (st.state !== 'waiting') return send(res, 410, '<!doctype html><p>This page has closed.</p>')
    if (req.method === 'GET') return fresh(res, 200)
    if (req.method !== 'POST') return refuse(res, 405, 'Not allowed')
    const origin = req.headers.origin
    if (!origin || (origin !== `http://127.0.0.1:${port}` && origin !== `http://localhost:${port}`)) return refuse(res, 403, 'Refused: the form must be sent from this page')
    if (req.headers['sec-fetch-site'] && !['same-origin', 'none'].includes(req.headers['sec-fetch-site'])) return refuse(res, 403, 'Refused: the form must be sent from this page')
    if (!String(req.headers['content-type'] || '').startsWith('application/x-www-form-urlencoded')) return refuse(res, 415, 'Refused')
    let body = '', size = 0
    req.on('data', c => { size += c.length; if (size > 32768) { req.destroy(); return } body += c })
    req.on('end', () => {
      if (size > 32768) return
      const form = Object.fromEntries(new URLSearchParams(body))
      if (!nonces.has(form.nonce)) return refuse(res, 403, 'This form has expired. Reload the page.')
      nonces.delete(form.nonce)
      const missing = items.filter((_, i) => !['ok', 'wrong'].includes(form[`a${i}`]))
      if (missing.length) return fresh(res, 400, `Please mark every answer (${missing.length} left).`)
      const wrong = items.filter((_, i) => form[`a${i}`] === 'wrong')
      if (wrong.length) {
        st.result = { wrong: wrong.map(w => ({ answer: w.path, shown: w.show, question: w.text })) }
        send(res, 200, '<!doctype html><p>Thanks. Nothing was filled. Your assistant will ask you about the answers you marked wrong.</p>'); finish('rejected')
      } else {
        st.result = { answers_confirmation: confirmationFor(items), confirmed: items.length }
        send(res, 200, '<!doctype html><p>Thanks. Your answers are confirmed. You can close this page.</p>'); finish('confirmed')
      }
    })
  })
  await new Promise((r, j) => { server.once('error', j); server.listen(0, '127.0.0.1', r) })
  st.url = `http://127.0.0.1:${server.address().port}/${token}`
  st.close = () => finish('closed')
  return { url: st.url, count: items.length, state: st }
}
