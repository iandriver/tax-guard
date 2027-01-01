// How current the rules are. The tool never goes online (privacy), so it can't check the IRS itself. Instead each
// release records the day its IRS sources were last checked (tools/check_irs_updates.py) and the IRS releases that
// were still pending then. Answers carry a warning once the check is old or a pending release date has passed.
export const RULES_CHECKED = '2027-01-01'
export const STALE_AFTER_DAYS = 60
// IRS documents still expected after RULES_CHECKED. Dates are when they usually appear; a later release of this
// tool that includes them removes the entry.
export const PENDING_IRS = [
  { after: '2027-01-20', what: 'Final 2026 Form 1040 instructions and the forms still in draft on 2027-01-01 (Schedule A and its instructions, Schedule D instructions, Forms 2210 and 8949, instructions for Forms 1116, 8863, 8949 and 8960, Pubs. 525, 550, 590-A, 590-B, 936, 969), and the Form 8606 instructions, which the IRS published in December 2026 and then took down for rework (the December version is used here)' },
  { after: '2027-02-15', what: '2026 Form 2210 instructions and 2027 Form 1040-ES (the underpayment and estimated-tax figures for 2026 use drafts and prior-year forms)' },
]
const day = 86400000
/** null when current, else a short warning the assistant should pass on. */
export function freshness(now = new Date()) {
  const age = Math.floor((now - new Date(RULES_CHECKED + 'T00:00:00Z')) / day)
  const passed = PENDING_IRS.filter(p => now >= new Date(p.after + 'T00:00:00Z'))
  if (age <= STALE_AFTER_DAYS && !passed.length) return null
  return {
    warning: `These rules were checked against IRS documents on ${RULES_CHECKED} (${age} days ago)${passed.length ? ', and the IRS has probably released newer documents since: ' + passed.map(p => p.what).join('; ') : ''}. Look for an updated version of this tool before relying on the numbers, and tell the filer.`,
    rules_checked: RULES_CHECKED, days_old: age, likely_newer_irs_documents: passed.map(p => p.what),
  }
}
// Every 2026 answer says it rests partly on draft IRS forms until the finals are pinned (a release empties
// PENDING_IRS). People run numbers in December for year-end moves, exactly when drafts can still change.
export function draftNotice(taxYear = 2026) {
  if (taxYear !== 2026 || !PENDING_IRS.length) return null
  return { notice: 'Some 2026 rules here come from DRAFT IRS forms and instructions. The IRS can still change them before filing season, so treat 2026 numbers as estimates and tell the filer.', still_draft: PENDING_IRS.map(p => p.what) }
}
