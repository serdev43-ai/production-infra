/** The incident service without a server. The rules come from rules.json, which is exported from the Python code. */

/** Python counts letters of every alphabet as \w and \b, JavaScript only Latin ones. */
function compile(source, flags) {
  const letter = '[\\p{L}\\p{N}_]'
  let inClass = false
  const pattern = source.replace(/\\(.)|[[\]]/g, (part, escaped) => {
    if (part === '[') inClass = true
    if (part === ']') inClass = false
    if (escaped === 'w') return inClass ? '\\p{L}\\p{N}_' : letter
    if (escaped === 'b') return `(?:(?<=${letter})(?!${letter})|(?<!${letter})(?=${letter}))`
    if (escaped === 'Z') return '$'
    return escaped === '"' || escaped === "'" ? escaped : part
  })
  return new RegExp(pattern, `${flags}u`)
}

export function createService(rules) {
  const hidden = rules.redact.map(({ pattern, flags, to }) => [compile(pattern, `g${flags}`), to.replace(/\\(\d)/g, '$$$1')])
  const causes = rules.explain.map((rule) => ({ ...rule, pattern: compile(rule.pattern, 'i') }))

  return {
    redact: (text) => hidden.reduce((result, [pattern, to]) => result.replace(pattern, to), text),

    /** The same as by_rules in incidents/explain.py. */
    explain({ app, alerts, facts = {}, logs }, language) {
      const uk = language === 'uk'
      const what = alerts.map(({ summary }) => `${summary.replace(/\.+$/, '')}.`).join(' ')
      const checks = []
      let cause = uk ? 'У логах немає явної причини.' : 'The logs do not show a clear cause.'
      let confidence = 'low'
      for (const rule of causes) {
        const line = logs.findLast((row) => rule.pattern.test(row))
        if (line === undefined) continue
        const [title, check] = rule[language]
        cause = `${title}. ${uk ? 'У логах' : 'In the logs'}: «${line.trim().slice(0, 200)}»`
        confidence = 'medium'
        checks.push(check.replace('{app}', app))
        break
      }
      const deploy = /version (\S+), (\d+) minutes/.exec(facts['last deploy'] ?? '')
      if (deploy && Number(deploy[2]) < 30) {
        const step = `ops rollback ${app}`
        checks.unshift(uk ? `${step}: версію ${deploy[1]} викладено ${deploy[2]} хв тому` : `${step}: version ${deploy[1]} was deployed ${deploy[2]} minutes ago`)
      }
      checks.push('ops status', uk ? `Grafana, логи застосунку ${app}` : `Grafana, logs of ${app}`)
      return { what, cause, confidence, checks: [...new Set(checks)].slice(0, 4) }
    },
  }
}
