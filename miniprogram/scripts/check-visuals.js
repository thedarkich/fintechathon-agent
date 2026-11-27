const assert = require('node:assert/strict')
const { plotParts } = require('../components/chart/plot')
const { batch } = require('../utils/notices')

for (const points of [[{y: 0}, {y: 100}], [{y: 100}, {y: 20}, {y: 70}], [{y: 50}, {y: 50}]]) {
  const part = plotParts([{type: 'line', points}])[0]
  part.segments.forEach((s, i) => {
    const angle = s.angle * Math.PI / 180
    assert(Math.abs(s.x + s.width * Math.cos(angle) - (i + 1) * 100 / (points.length - 1)) < 1e-8)
    assert(Math.abs(s.y + s.width * Math.sin(angle) * 3 - (100 - points[i + 1].y)) < 1e-8)
  })
}
const future = '2026-12-01T09:00:00+08:00'
assert.equal(batch(future, {items: [], now: '2026-11-27T00:00:00Z'}).cursor, future)
const alert = {id: 'market-1', at: future}
assert.equal(batch('2026-11-26', {items: [alert]}, ['market-1']).items.length, 0)
assert.equal(batch('2026-11-26', {items: [alert, alert]}, []).items.length, 1)
assert.equal(batch('', {items: [alert]}).items.length, 0)
assert.equal(batch('', {items: [alert]}).cursor, future)
console.log('Line geometry and notification replay checks passed')
