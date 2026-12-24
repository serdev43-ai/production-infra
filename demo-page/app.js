import { createService } from './explain.js'

const TEXTS = {
  en: {
    other: 'Українська', code: 'Code on GitHub', title: 'Watch a release go wrong and nobody notice',
    lead: 'One server, several applications, releases without downtime, alerts with an explanation, backups that are proven to restore. A page cannot run a server, so this is a recording of a real run on a laptop.',
    run: 'The recorded run', runAbout: 'Every number, line and message below was recorded on the local stand from the repository. Playback is faster than real life. You can repeat the run yourself: it needs only Docker.',
    tabs: { release: 'Release and rollback', incident: 'Incident', backup: 'Lost data' },
    about: {
      release: 'Eight visitors keep sending requests. Version 2 is released, then a version that is broken on purpose, then one command returns version 1.',
      incident: 'The application starts to fail: its database has no free connections. The alert goes to Telegram, then the incident service reads the logs and explains. The messages are in Ukrainian, as set on the stand.',
      backup: 'A copy is made, restored into an empty database and compared. Then all orders are deleted and brought back. The first attempt to restore is refused: it needs a confirmation.',
    },
    play: 'Play', pause: 'Pause', again: 'Play again', seek: 'Moment of the recording',
    requests: 'requests', failed: 'failed', version: 'version for visitors', explained: 'to the explanation', orders: 'orders in the database',
    answers: { 1: 'answered by version 1', 2: 'answered by version 2', failed: 'failed' }, perSecond: 'requests per second',
    chart: (requests, failed) => `Requests per second by version. ${requests} requests, ${failed} failed.`,
    terminal: 'On the server', telegram: 'In Telegram', confirm: 'the application starts to answer with errors', repair: 'the application is repaired', lost: 'DELETE FROM orders',
    try: 'Check a log yourself', tryAbout: 'These are the rules of the incident service that work without a model. Secrets and personal data are cut out first, then the probable cause is found. Everything happens on this page: the text is not sent anywhere.',
    examples: 'Examples', log: 'Lines of a log', deployed: 'A new version was released 4 minutes ago', clean: 'What leaves the server', message: 'What arrives in Telegram',
    alert: 'The site shop has not answered for more than a minute', what: 'What happened', cause: 'Probable cause', guess: ' (a guess)', checks: 'What to check', by: 'Rules, no model',
    footer: 'In the full version Claude can explain instead of the rules. The recording was made without it.',
  },
  uk: {
    other: 'English', code: 'Код на GitHub', title: 'Реліз ламається, а відвідувачі цього не бачать',
    lead: 'Один сервер, кілька застосунків, релізи без простою, алерти з поясненням, резервні копії з доведеним відновленням. Сторінка не може запустити сервер, тому це запис справжнього прогону на ноутбуці.',
    run: 'Записаний прогін', runAbout: 'Кожне число, рядок і повідомлення нижче записано на локальному стенді з репозиторію. Відтворення швидше, ніж насправді. Прогін можна повторити самому: потрібен лише Docker.',
    tabs: { release: 'Реліз і відкат', incident: 'Аварія', backup: 'Втрачені дані' },
    about: {
      release: 'Вісім відвідувачів безперервно надсилають запити. Виходить версія 2, потім навмисно зламана версія, потім одна команда повертає версію 1.',
      incident: 'Застосунок починає падати: у бази немає вільних підключень. Алерт іде в Telegram, потім сервіс інцидентів читає логи й пояснює.',
      backup: 'Копію зроблено, відновлено в порожню базу й порівняно. Потім усі замовлення видалено й повернуто. Перша спроба відновлення відхилена: потрібне підтвердження.',
    },
    play: 'Дивитися', pause: 'Пауза', again: 'Ще раз', seek: 'Момент запису',
    requests: 'запитів', failed: 'з помилкою', version: 'версія для відвідувачів', explained: 'до пояснення', orders: 'замовлень у базі',
    answers: { 1: 'відповіла версія 1', 2: 'відповіла версія 2', failed: 'помилка' }, perSecond: 'запитів за секунду',
    chart: (requests, failed) => `Запити за секунду за версіями. Усього ${requests}, з помилкою ${failed}.`,
    terminal: 'На сервері', telegram: 'У Telegram', confirm: 'застосунок починає відповідати помилками', repair: 'застосунок полагоджено', lost: 'DELETE FROM orders',
    try: 'Перевірте лог самі', tryAbout: 'Це правила сервісу інцидентів, які працюють без моделі. Спершу вирізаються секрети й персональні дані, потім шукається ймовірна причина. Усе відбувається на цій сторінці: текст нікуди не надсилається.',
    examples: 'Приклади', log: 'Рядки логу', deployed: 'Нову версію викладено 4 хвилини тому', clean: 'Що виходить за межі сервера', message: 'Що приходить у Telegram',
    alert: 'Сайт shop не відповідає понад хвилину', what: 'Що сталося', cause: 'Ймовірна причина', guess: ' (здогад)', checks: 'Що перевірити', by: 'Без моделі, за правилами',
    footer: 'У повній версії замість правил може пояснювати Claude. Запис зроблено без нього.',
  },
}
const EXAMPLES = {
  'too many clients': '09:12:01 web: GET /api/orders 200\n09:12:44 web: psycopg.OperationalError: connection to server at "db" (172.18.0.2), port 5432 failed: FATAL: sorry, too many clients already',
  'password failed': '09:12:01 web: connecting to postgresql://shop:Qw3rty-2026@db:5432/shop\n09:12:01 web: FATAL: password authentication failed for user "shop"\n09:12:03 web: order of anna@example.test, +380 67 123 45 67, was not saved',
  'no space left': '09:12:01 db: PANIC: could not write to file "pg_wal/xlogtemp.31": No space left on device\n09:12:02 web: Authorization: Bearer eyJhbGciOi.eyJzdWIiOi.SflKxwRJ rejected',
  'column does not exist': '09:12:01 web: started\n09:12:09 web: psycopg.errors.UndefinedColumn: column orders.discount does not exist',
}
const SPEED = { release: 6, incident: 8, backup: 6 }
const COLORS = { 1: '--old', 2: '--new', failed: '--bad' }

const $ = (id) => document.getElementById(id)
const load = async (name) => (await fetch(name)).json()
const [rules, release, incident, backup] = await Promise.all(['rules.json', 'data/release.json', 'data/incident.json', 'data/backup.json'].map(load))
const service = createService(rules)
const RUNS = { release, incident, backup }
const memory = (action) => {
  try {
    return action(localStorage)
  } catch {
    return null
  }
}

let language = memory((store) => store.getItem('locale')) ?? (navigator.language.startsWith('uk') ? 'uk' : 'en')
let scene = 'release'
// The end of the recording is shown first, so that the page is not empty.
let at = RUNS[scene].length
let frame

function element(tag, text = '', className = '') {
  const node = document.createElement(tag)
  node.textContent = text
  if (className) node.className = className
  return node
}
/** Telegram gets HTML, but only bold and italic text. Everything else stays text. */
function rich(node, html) {
  const parsed = new DOMParser().parseFromString(html, 'text/html').body
  for (const child of parsed.childNodes) node.append(['B', 'I'].includes(child.nodeName) ? element(child.nodeName, child.textContent) : child.textContent)
  return node
}
const clock = (seconds) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`

// --- the recording ------------------------------------------------------------

function draw() {
  const t = TEXTS[language]
  const run = RUNS[scene]
  const events = run.events.filter((event) => event.at <= at)
  const playing = frame !== undefined
  $('play').textContent = playing ? t.pause : at >= run.length ? t.again : t.play
  $('seek').max = run.length
  $('seek').value = at
  $('seek').setAttribute('aria-valuetext', clock(at))
  $('clock').textContent = `${clock(at)} / ${clock(run.length)}`

  const steps = run.traffic.slice(0, Math.floor(at / run.step) + 1)
  const count = (names) => steps.reduce((sum, step) => sum + names.reduce((part, name) => part + (step[name] ?? 0), 0), 0)
  const failed = count(['failed'])
  const requests = count(['1', '2', 'slow', 'failed'])
  const number = (value) => value.toLocaleString(language)
  const numbers = []
  if (scene === 'release') numbers.push([steps.findLast((step) => step[1] || step[2])?.[2] ? '2' : '1', t.version])
  if (run.traffic.length) numbers.push([number(requests), t.requests], [number(failed), t.failed])
  if (scene === 'incident') {
    const broken = events.find((event) => event.kind === 'break')
    const explained = events.find((event) => event.text.includes('🔎'))
    numbers.push([explained ? clock(explained.at - broken.at) : '…', t.explained])
  }
  if (scene === 'backup') numbers.push([events.findLast((event) => event.kind === 'orders')?.text.split('|')[0] ?? '…', t.orders])
  $('numbers').replaceChildren(...numbers.map(([value, name]) => {
    const item = element('div')
    item.append(element('dt', name), element('dd', value))
    return item
  }))

  $('traffic').hidden = !run.traffic.length
  if (run.traffic.length) chart(run, steps.length, t.chart(number(requests), number(failed)))

  const lines = events.flatMap((event) => {
    const text = { break: t.confirm, repair: t.repair }[event.kind] ?? event.text
    if (event.kind === 'exit' || event.kind === 'telegram' || event.kind === 'orders') return []
    const line = element('li', '', event.kind === 'command' ? 'command' : /FAILED|unhealthy/.test(event.text) || event.kind === 'break' ? 'bad' : '')
    line.append(element('time', clock(event.at)), element('span', text))
    return [line]
  })
  $('terminal').replaceChildren(...lines)
  $('telegram').hidden = scene !== 'incident'
  $('messages').replaceChildren(...events.filter((event) => event.kind === 'telegram').map((event) => {
    const message = rich(element('div', '', 'message'), event.text.trim())
    message.append(element('time', clock(event.at)))
    return message
  }))
}

function chart(run, shown, label) {
  const t = TEXTS[language]
  const names = ['1', '2', 'failed'].filter((name) => run.traffic.some((step) => step[name]))
  const width = 1000
  const height = 150
  const highest = Math.max(...run.traffic.map((step) => names.reduce((sum, name) => sum + (step[name] ?? 0), 0)))
  const x = (index) => (index / run.traffic.length) * width
  const base = new Array(shown).fill(0)
  const areas = names.map((name) => {
    let top = ''
    let bottom = ''
    for (let i = 0; i < shown; i++) {
      const from = base[i]
      base[i] += run.traffic[i][name] ?? 0
      const y = (value) => (height - (value / highest) * height).toFixed(1)
      top += `L${x(i).toFixed(1)} ${y(base[i])}L${x(i + 1).toFixed(1)} ${y(base[i])}`
      bottom = `L${x(i + 1).toFixed(1)} ${y(from)}L${x(i).toFixed(1)} ${y(from)}${bottom}`
    }
    return `<path d="M${top.slice(1)}${bottom}Z" fill="var(${COLORS[name]})"/>`
  })
  const commands = run.events.filter((event) => ['command', 'break', 'repair'].includes(event.kind))
  const marks = commands.map((event) => `<path d="M${x(event.at / run.step).toFixed(1)} 0V${height}" stroke="var(--ink)" stroke-dasharray="3 4" vector-effect="non-scaling-stroke"/>`)
  const svg = $('chart')
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`)
  svg.setAttribute('preserveAspectRatio', 'none')
  svg.setAttribute('aria-label', label)
  // Only numbers and names from this file get here.
  svg.innerHTML = `${areas.join('')}${marks.join('')}<path d="M0 ${height}H${width}" stroke="var(--line)" vector-effect="non-scaling-stroke"/>`
  $('legend').replaceChildren(
    ...names.map((name) => {
      const item = element('span', t.answers[name])
      item.style.setProperty('--color', `var(${COLORS[name]})`)
      return item
    }),
    document.createTextNode(`0–${Math.round(highest / run.step)} ${t.perSecond}`),
  )
}

function stop() {
  cancelAnimationFrame(frame)
  frame = undefined
}
function play() {
  if (at >= RUNS[scene].length) at = 0
  let before = performance.now()
  let drawn = 0
  const tick = (time) => {
    at = Math.min(RUNS[scene].length, at + ((time - before) / 1000) * SPEED[scene])
    before = time
    if (at >= RUNS[scene].length) stop()
    else frame = requestAnimationFrame(tick)
    if (time - drawn > 80 || frame === undefined) {
      drawn = time
      draw()
    }
  }
  frame = requestAnimationFrame(tick)
  draw()
}
$('play').onclick = () => {
  if (frame === undefined) return play()
  stop()
  draw()
}
$('seek').oninput = () => {
  stop()
  at = Number($('seek').value)
  draw()
}

function choose(name) {
  stop()
  scene = name
  at = RUNS[scene].length
  render()
}

// --- the log of the visitor ---------------------------------------------------

function check() {
  const t = TEXTS[language]
  const clean = service.redact($('log').value)
  // Marks are the only thing that is added to the text.
  $('clean').replaceChildren(...clean.split(/(\[(?:secret|token|key|email|phone|number|ip)\])/).map((part, index) => (index % 2 ? element('mark', part) : part)))
  const answer = service.explain({
    app: 'shop', alerts: [{ summary: t.alert }], logs: clean.split('\n').filter((line) => line.trim()),
    facts: $('deployed').checked ? { 'last deploy': 'version 8f31c2a, 4 minutes ago' } : {},
  }, language)
  $('answer').replaceChildren(
    '🔎 ', element('b', 'shop'), '\n', element('b', `${t.what}: `), answer.what, '\n', element('b', `${t.cause}${answer.confidence === 'low' ? t.guess : ''}: `), answer.cause, '\n',
    element('b', `${t.checks}:`), answer.checks.map((step, index) => `\n${index + 1}. ${step}`).join(''), '\n', element('i', t.by),
  )
}
$('log').oninput = $('deployed').onchange = check
$('log').value = EXAMPLES['password failed']

// --- the page -----------------------------------------------------------------

function render() {
  const t = TEXTS[language]
  document.documentElement.lang = language
  for (const node of document.querySelectorAll('[data-t]')) node.textContent = t[node.dataset.t]
  $('language').textContent = t.other
  $('seek').setAttribute('aria-label', t.seek)
  $('about').textContent = t.about[scene]
  $('tabs').replaceChildren(...Object.keys(RUNS).map((name) => {
    const tab = element('button', t.tabs[name])
    tab.type = 'button'
    tab.setAttribute('role', 'tab')
    tab.setAttribute('aria-selected', name === scene)
    tab.setAttribute('aria-controls', 'panel')
    tab.onclick = () => {
      choose(name)
      $('tabs').querySelector('[aria-selected=true]').focus()
    }
    return tab
  }))
  $('examples').replaceChildren(...Object.entries(EXAMPLES).map(([name, text]) => {
    const button = element('button', name)
    button.type = 'button'
    button.onclick = () => {
      $('log').value = text
      check()
    }
    return button
  }))
  draw()
  check()
}
$('language').onclick = () => {
  language = language === 'uk' ? 'en' : 'uk'
  memory((store) => store.setItem('locale', language))
  render()
}
render()
