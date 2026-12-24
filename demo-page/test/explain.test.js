import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { createService } from '../explain.js'

const json = (name) => JSON.parse(readFileSync(new URL(name, import.meta.url), 'utf8'))
const service = createService(json('../rules.json'))

for (const { language, log, clean, facts, answer } of json('./expected.json')) {
  test(`${language}: ${log.slice(0, 50).replaceAll('\n', ' ')}`, () => {
    assert.equal(service.redact(log), clean)
    const incident = { app: 'shop', alerts: [{ summary: 'Shop is down' }], facts, logs: clean.split('\n') }
    assert.deepEqual(service.explain(incident, language), answer)
  })
}
