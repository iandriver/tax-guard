// Plays the filer on the identity page: load it, take the one-time code, submit the fields.
import http from 'node:http'
export const FILER = { you_first: 'Pat Q', you_last: 'Sample', you_ssn: '123-45-6789', you_ssn_again: '123-45-6789',
  spouse_first: 'Lee', spouse_last: 'Sample', spouse_ssn: '234-56-7891', spouse_ssn_again: '234567891',
  street: '100 Elm Street', city: 'Ann Arbor', state: 'MI', zip: '48104',
  dep0_first: 'Robin', dep0_last: 'Sample', dep0_ssn: '345-67-8912', dep0_ssn_again: '345678912', dep0_rel: 'Daughter',
  routing: '011000015', routing_again: '011000015', account: '000123456789', account_again: '000123456789', acct_type: 'checking' }
export const SECRETS = ['123456789', '123-45-6789', '234567891', '234-56-7891', '345678912', '345-67-8912', '011000015', '000123456789', 'Pat Q', 'Robin', 'Elm Street', 'Ann Arbor']
const req = (url, method, body) => new Promise((res, rej) => {
  const u = new URL(url)
  const q = http.request({ host: u.hostname, port: u.port, path: u.pathname, method, headers: body ? { 'Content-Type': 'application/x-www-form-urlencoded', Origin: u.origin } : {} },
    s => { let d = ''; s.on('data', c => d += c); s.on('end', () => res({ status: s.statusCode, body: d })) })
  q.on('error', rej); if (body) q.write(body); q.end()
})
export async function submitPage(url, fields = FILER) {
  const g = await req(url, 'GET')
  const nonce = /name="nonce" value="([^"]+)"/.exec(g.body)?.[1]
  return req(url, 'POST', new URLSearchParams({ ...fields, nonce }).toString())
}

// Plays the filer on the answer check page: mark every answer Right (or the listed rows Wrong).
export async function confirmPage(url, { wrongRows = [] } = {}) {
  const g = await req(url, 'GET')
  const nonce = /name="nonce" value="([^"]+)"/.exec(g.body)?.[1]
  const rows = [...g.body.matchAll(/name="a(\d+)" value="ok"/g)].map(m => Number(m[1]))
  const f = { nonce }; for (const i of rows) f[`a${i}`] = wrongRows.includes(i) ? 'wrong' : 'ok'
  const r = await req(url, 'POST', new URLSearchParams(f).toString())
  return { ...r, page: g.body, rows: rows.length }
}
