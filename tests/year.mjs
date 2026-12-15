// Tax year for a test run: TAX_YEAR=2025 node tests/random_wages.test.mjs
// Loads the engine for that year and turns the 2026 answer names the tests use into that year's names.
export const YEAR = Number(process.env.TAX_YEAR || 2026)
const engine = await import(`../mcp/engine.mjs?year=${YEAR}`)
const rename = o => o && Object.fromEntries(Object.entries(o).map(([k, v]) => [YEAR === 2025 ? k.replace(/BornBefore1962$/, 'BornBefore1961') : k, v]))
// Layer 14: tests aimed at other layers answer "no" to the NIIT and AMT other-items questions unless they say otherwise
// (random_layer14 answers them itself). The NIIT and AMT are still figured.
export const NIIT_AMT_NO = { niitOtherItems: false, amtOtherItems: false, form5329OtherParts: false }   // layer 18: no Coverdell/529/ABLE parts
// HOH/QSS eligibility (v0.27): tests aimed at other layers answer yes; tests/scenarios*.json check the questions themselves
export const FILING_STATUS_OK = { hohConsideredUnmarried: true, hohHomeAndQualifyingPerson: true, qssSpouseDiedInTime: true, qssOtherConditions: true }
export const evaluate = input => engine.evaluate({ ...input, answers: { ...NIIT_AMT_NO, ...FILING_STATUS_OK, ...rename(input.answers || {}) } })
export const Y25 = YEAR === 2025
export const evaluateAsIs = engine.evaluate   // no renaming (scenarios spell each year's names themselves)
// Layer 11: answers that keep the family credits out of tests aimed at other layers (no other earned income,
// no EIC). Tests of the family credits themselves answer these one by one.
export const NO_FAMILY_CREDITS = { otherIncomeIncludesEarnedIncome: false, eicFilerConditions: false, eicQualifyingChildOfAnother: false, eicChildlessAgeHome: false }
// Layer 13: answering that the filer has K-1 or other QBI sources keeps line 13b typed (the pre-layer-13 behaviour),
// so tests aimed at other layers keep checking their own lines with the QBI amount they type.
export const NO_QBI = { qbiOtherSources: true }
