// The IRS Identity Protection PIN (IP PIN): advice only. The tool never asks for, takes or stores a PIN, and its
// input has no field that could hold one. Rules with IRS quotes are in rules/identity_pin.yaml; the details that are
// only on IRS web pages (the yearly online outage, mailing times, phone hours) were read on PAGES_CHECKED.
export const PAGES_CHECKED = '2027-01-01'
export const PAGES = {
  get: 'https://www.irs.gov/identity-theft-fraud-scams/get-an-identity-protection-pin',
  lost: 'https://www.irs.gov/identity-theft-fraud-scams/retrieve-your-ip-pin',
  faq: 'https://www.irs.gov/identity-theft-fraud-scams/frequently-asked-questions-about-the-identity-protection-personal-identification-number-ip-pin',
  report: 'https://www.irs.gov/help/report-fraud/report-fake-irs-treasury-or-tax-related-emails-and-messages',
}
export const SITUATIONS = ['get_one', 'lost_or_not_received', 'return_rejected', 'suspicious_message']
// Form 15227 (Rev. January 2026), item 3
export const FORM_15227_AGI = { individual: 84000, joint: 168000 }
const PHONE = '800-908-4490 (Monday to Friday, 7 a.m. to 7 p.m. your local time)'
const TAC = 'Call 844-545-5640 for an appointment at a Taxpayer Assistance Center.'

/** The IRS takes the online PIN system down each year from about mid-November to mid-January. */
export function onlineOutage(now = new Date()) {
  const m = now.getMonth() + 1, d = now.getDate()
  return (m === 11 && d >= 16) || m === 12 || (m === 1 && d <= 15)
}

const SAFETY = [
  'The IRS never calls, texts or emails to ask for an IP PIN. Anyone who does is a scammer, even if they already know your name or SSN.',
  'Type irs.gov into the browser yourself. Don\'t use a link from a text, email, ad or search result.',
  'Type the PIN only into your tax software, or give it to the preparer you chose, when you are ready to file. Never put it in this chat.',
]

/** One line for the end of a return: worth doing, never required. */
export const IP_PIN_SUGGESTION = 'Before filing, consider an IRS Identity Protection PIN: a free six-digit number that helps stop a thief from filing a return with your SSN. It is optional. If you already have one, the e-filed return is rejected without it. The IRS never calls, texts or emails to ask for it.'

export function ipPinAdvice({ situation = 'get_one', canUseOnlineAccount, under18, lastFiledAgi, lastFiledJointly } = {}, now = new Date()) {
  const down = onlineOutage(now)
  const outage = 'The IRS takes the online PIN system down each year from about mid-November to mid-January, so it is probably offline today. The page at the top of official_pages shows the current dates.'
  const out = { situation, steps: [], rules: ['ippin.never_share'] }

  if (situation === 'get_one') {
    out.rules.unshift('ippin.what', 'ippin.routes', 'ippin.new_each_year', 'ippin.on_return')
    out.good_to_know = [
      'It is optional and free, and you don\'t need to have been a victim of identity theft.',
      'Once you have one, every federal return you file that year needs it, including late returns for earlier years. The number changes every year.',
      'If you sign up online, the IRS doesn\'t mail next year\'s number: you look it up in your account each January. Online you can also choose one year only.',
      'Each spouse gets their own. Parents and guardians can ask for one for a child.',
    ]
    const limit = lastFiledJointly ? FORM_15227_AGI.joint : FORM_15227_AGI.individual
    const over = lastFiledAgi !== undefined && lastFiledJointly !== undefined && lastFiledAgi >= limit
    const online = { route: 'IRS online account or the IRS app', how: 'Sign in at irs.gov, open Profile, then the IP PIN section. New accounts verify your identity first.',
      time: 'Right away, when the system is up', ...(down ? { offline_now: outage } : {}) }
    const form = { route: 'Form 15227', how: `For last filed AGI under $${FORM_15227_AGI.individual.toLocaleString('en-US')} ($${FORM_15227_AGI.joint.toLocaleString('en-US')} if that return was married filing jointly). Submit it at irs.gov, or by mail or fax.`,
      time: 'PIN mailed usually 4 to 6 weeks after the IRS verifies you',
      watch_for: `The IRS does phone you to check your identity after this form. That call never asks for an IP PIN. If you doubt it, hang up and call the IRS yourself at ${PHONE}.` }
    const visit = { route: 'In person at an IRS office', how: `${TAC} Bring one government picture ID and one more form of ID. For a child, also bring two documents for the child.`, time: 'PIN mailed usually within 3 weeks' }
    const routes = []
    if (!under18 && canUseOnlineAccount !== false) routes.push(online)
    if (!over) routes.push(form)
    routes.push(visit)
    out.routes = routes
    if (under18) out.steps.push('Someone under 18 can\'t sign up online. A parent or guardian uses Form 15227 or an in-person appointment.')
    if (over) out.steps.push(`Form 15227 is left out: last filed AGI has to be under $${limit.toLocaleString('en-US')}.`)
    out.steps.push(routes[0] === online
      ? (down ? 'If you can wait, sign up online once the system is back in mid-January. That is usually sooner than a mailed PIN.' : 'Start with the online account: it is the fastest.')
      : `Start with ${routes[0] === form ? 'Form 15227' : 'an in-person appointment'}.`)
    out.steps.push('Don\'t hold up a return past its due date to wait for a PIN. Without one assigned to you, you file as usual and leave the PIN spaces blank.')
  }

  if (situation === 'lost_or_not_received') {
    out.rules.unshift('ippin.lost', 'ippin.new_each_year')
    if (under18) out.steps.push(`A child's lost PIN can't be looked up online. Call ${PHONE}.`)
    else {
      if (canUseOnlineAccount !== false) out.steps.push(`Look it up in your IRS online account or the IRS app, under Profile.${down ? ' ' + outage : ''}`)
      out.steps.push(`${canUseOnlineAccount === false ? 'Call' : 'If you can\'t get in, call'} ${PHONE}. After verifying you, the IRS mails it within 21 days to the address it has on file.`)
    }
    out.steps.push('The IRS can\'t mail it again during the yearly November to January shutdown, or if you first signed up this calendar year.',
      'Don\'t file Form 15227 for a lost PIN. It is only for people who don\'t have one.',
      'If you can\'t get it either way, mail a paper return without it. The IRS checks it by hand, so a refund can be slower.',
      'Last year\'s number won\'t work.')
  }

  if (situation === 'return_rejected') {
    out.rules.unshift('ippin.on_return', 'ippin.lost', 'ippin.already_filed')
    out.steps.push('Read the reject message first. These three look alike and have different fixes.')
    out.cases = [
      { message: 'IP PIN missing or wrong', fix: `The message says whose it is: yours, your spouse's or a dependent's. Get that person's current PIN (this calendar year's, even on a late return), enter it in the software and e-file again. To find it: IRS online account, or ${PHONE}.` },
      { message: 'Someone already claimed your dependent', fix: 'You can still e-file if the first taxpayer listed on your return has an IP PIN and enters it. First check that the dependent is yours to claim.' },
      { message: 'A return was already filed with your SSN', fix: 'This can be identity theft. Check that you or your spouse didn\'t already file. If not, mail a paper return with Form 14039 (Identity Theft Affidavit) attached.' },
    ]
    out.steps.push('The five-digit PIN you make up to sign an e-filed return is a different number. So is last year\'s AGI, which the software uses to check it is you.')
  }

  if (situation === 'suspicious_message') {
    out.steps.push('Don\'t reply, click a link, open an attachment or call the number in the message.',
      'For an email, forward it to phishing@irs.gov, as an attachment if you can. For a text, call or letter, follow the steps on the IRS reporting page. Then delete it.',
      'To see whether the IRS really needs something, type irs.gov yourself and sign in to your account.')
    out.if_you_already_shared = [`Call the IRS at ${PHONE} and say your IP PIN or SSN was given to a scammer.`, 'If you gave your SSN or bank details, follow the steps at identitytheft.gov and call your bank.']
    out.warning_signs = ['Asks for your IP PIN, SSN, password or a sign-in code', 'Says your PIN has "expired" or must be "activated" or "verified"', 'Charges a fee to get a PIN (the IRS gives it for free)', 'Threatens arrest, or wants gift cards, crypto or a wire', 'Links to an address that doesn\'t end in irs.gov']
    out.real_contact = 'The IRS does mail letters, including notice CP01A, which carries a new IP PIN. If you sent in Form 15227 it also phones to verify you. Neither asks for your IP PIN.'
  }
  out.safety = SAFETY
  out.official_pages = situation === 'suspicious_message' ? [PAGES.report, PAGES.get] : situation === 'get_one' ? [PAGES.get, PAGES.faq] : [PAGES.lost, PAGES.faq]
  out.pages_checked = PAGES_CHECKED
  return out
}
