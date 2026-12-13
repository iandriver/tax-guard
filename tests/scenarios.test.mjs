// Worked examples. Each one targets a specific mistake a chatbot is likely to make.
import fs from 'node:fs'
// TAX_YEAR=2025 runs tests/scenarios_2025.json against the 2025 rules
import { evaluateAsIs as evaluate, YEAR, Y25 } from './year.mjs'
const cases = JSON.parse(fs.readFileSync(new URL(Y25 ? './scenarios_2025.json' : './scenarios.json', import.meta.url)))
let fails = 0
for (const c of cases) {
  if (c.expect.error) {   // the engine must refuse this input with a message that says why
    let msg = null; try { evaluate(c.input) } catch (e) { msg = e.message }
    const ok = msg?.includes(c.expect.error)
    console.log(`${ok ? 'ok  ' : 'FAIL'}  ${c.name}${ok ? '' : `\n      expected an error containing "${c.expect.error}", got ${msg}`}`)
    fails += !ok; continue
  }
  const out = evaluate(c.input)
  const get = p => {
    const l = out.lines.find(x => x.fact === p); if (l) return l.value
    const w = (out.qdcgt_worksheet || []).find(x => `/qdcgtLine${x.line}` === p); if (w) return w.value
    let m = p.match(/^sales\[(\d+)\]\.(\w+)$/); if (m) return out.sales?.[+m[1]]?.[m[2]]
    m = p.match(/^ssws\.(\d+)$/); if (m) return (out.social_security_worksheet || []).find(x => x.line === +m[1])?.value ?? null
    m = p.match(/^schedD\.(\w+)$/); if (m) return (out.scheduleD || []).find(x => x.line === m[1])?.h
    m = p.match(/^schedC\.(\d+)\.(\w+)$/); if (m) return out.scheduleC?.[+m[1]]?.[m[2]]
    m = p.match(/^f8889\.(\d+)\.(\w+)$/); if (m) return out.form8889?.[+m[1]]?.[m[2]]
    m = p.match(/^f8995row\.(\d+)$/); if (m) return out.form8995?.line1?.[+m[1]]?.qbi
    m = p.match(/^f8960\.(\w+)$/); if (m) return out.form8960?.[m[1]] ?? null
    m = p.match(/^f6251\.(\w+)$/); if (m) return out.form6251?.lines?.[m[1]] ?? out.form6251?.partIIILines?.[m[1]] ?? null
    m = p.match(/^iso\.(\d+)\.(\w+)$/); if (m) return out.form6251?.iso?.[+m[1]]?.[m[2]] ?? null
    m = p.match(/^f8863\.(\w+)$/); if (m) return out.form8863?.lines?.[`line${m[1]}`] ?? null
    m = p.match(/^stu\.(\d+)\.(\w+)$/); if (m) return out.form8863?.students?.[+m[1]]?.[m[2]] ?? null
    m = p.match(/^sli\.(\w+)$/); if (m) return out.studentLoanWorksheet?.[`line${m[1]}`] ?? null
    m = p.match(/^k\.(\d+)\.(\w+)$/); if (m) return out.form1099K?.[+m[1]]?.[m[2]]
    m = p.match(/^ded\.scheduleA\.(\w+)$/); if (m) return out.deductions?.scheduleA?.[m[1]]
    m = p.match(/^ded\.(\w+)$/); if (m) return out.deductions?.[m[1]]
    if (p in out) return out[p]
    if (p.startsWith('/') && out.fact) return out.fact(p)
    return out._raw?.[p]
  }
  const errs = []
  for (const [k, want] of Object.entries(c.expect)) {
    if (k === 'stops') { const got = out.stops.map(s => s.fact).sort(); if (JSON.stringify(got) !== JSON.stringify([...want].sort())) errs.push(`stops ${JSON.stringify(got)} != ${JSON.stringify(want)}`) }
    else if (k === 'flags') { const got = out.flags.map(s => s.fact); for (const f of want) if (!got.includes(f)) errs.push(`missing flag ${f}`) }
    else if (k === 'noFlags') { const got = out.flags.map(s => s.fact); for (const f of want) if (got.includes(f)) errs.push(`unexpected flag ${f}`) }
    else if (k === 'labels') { for (const [f, txt] of Object.entries(want)) { const l = out.lines.find(x => x.fact === f); if (!l?.line?.includes(txt)) errs.push(`label of ${f} lacks "${txt}": ${l?.line}`) } }
    else if (k === 'noQuestions') { const got = out.questions.map(q => `${q.where}.${q.answerKey}`); for (const q of want) if (got.includes(q)) errs.push(`unexpected question ${q}`) }
    else if (k === 'questions') { const got = out.questions.map(q => `${q.where}.${q.answerKey}`); for (const q of want) if (!got.includes(q)) errs.push(`missing question ${q} (got ${got})`) }
    else { const got = k === '/scheduleDRequired' ? out.scheduleDRequired : get(k); if (got !== want) errs.push(`${k}: got ${got}, want ${want}`) }
  }
  console.log(`${errs.length ? 'FAIL' : 'ok  '}  ${c.name}${errs.length ? '\n      ' + errs.join('\n      ') : ''}`)
  fails += errs.length > 0
}
console.log(`\n${cases.length - fails} of ${cases.length} ${YEAR} scenarios pass.`)
process.exit(fails ? 1 : 0)
