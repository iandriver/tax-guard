// Release check: start the packaged server the way `npx -y tax-guard` does, list its tools, run one calculation.
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
const server = process.argv[2] || path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'mcp', 'server.bundle.mjs')
const c = new Client({ name: 'smoke', version: '1' })
await c.connect(new StdioClientTransport({ command: process.execPath, args: [server] }))
const tools = (await c.listTools()).tools.map(t => t.name)
const r = await c.callTool({ name: 'tax1099_prepare', arguments: { filingStatus: 'single', interest: [{ box1: 1000 }], answers: { hasForeignAccountOrTrust: false, hasOutOfScopeInterestItems: false, hasOtherIncomeOrAdjustments: false }, deductions: { canBeClaimedAsDependent: false, hasOtherItemizedDeductions: false } } })
await c.close()
const ok = tools.length >= 16 && !r.isError
console.log(ok ? `smoke: ${tools.length} tools, tax1099_prepare answered` : `smoke FAILED: ${tools.length} tools, ${r.content?.[0]?.text?.slice(0, 200)}`)
process.exit(ok ? 0 : 1)
