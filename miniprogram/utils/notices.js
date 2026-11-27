// Do not replace the notification cursor with wall-clock time on an empty poll:
// demo notification dates can be ahead of the real clock and would be replayed.
function batch(after, response, seen) {
  const ordered = (response.items || []).slice().reverse()
  const ids = new Set(seen || [])
  const fresh = ordered.filter((n) => {
    if (ids.has(n.id)) return false
    ids.add(n.id)
    return true
  })
  return {
    items: after ? fresh : [],
    cursor: ordered.length ? ordered[ordered.length - 1].at : (after || response.now || '')
  }
}
module.exports = { batch }
