// The chat's places card: the phone's position for a search, and what the card shows of the bank's answer
// (POST /api/channels/miniprogram/places/search, the same search as the bank app's card).

// The phone's position, WGS-84 as a browser gives it (the bank converts for Chinese maps). WeChat asks the customer once
// (app.json: permission.scope.userLocation); no, or no position, is null and the search goes on around the place they
// named or the bank's default area. Sent only with that search, never kept.
function location() {
  return new Promise((resolve) => {
    if (!wx.getLocation) { resolve(null); return }
    wx.getLocation({
      type: 'wgs84',
      success: (res) => resolve({ lat: Number(res.latitude.toFixed(5)), lon: Number(res.longitude.toFixed(5)) }),
      fail: () => resolve(null)
    })
  })
}

// what the card shows of a search: where it looked, and the first five places with one short line of facts each
function view(res, en) {
  const where = res.located === 'device' ? (en ? 'Near you' : '在你附近找的')
    : res.located === 'named' ? (en ? `Near ${res.label}` : `在${res.label}附近找的`)
      : (en ? `No location from the phone: looked around ${res.label}` : `没拿到你的位置，先按${res.label}附近找`)
  const items = (res.items || []).slice(0, 5).map((p) => {
    const facts = []
    if (p.rating) facts.push(`★${p.rating}`)
    if (p.cost_yuan) facts.push(en ? `about ¥${p.cost_yuan} each` : `人均¥${p.cost_yuan}`)
    if (p.distance_m !== null && p.distance_m !== undefined) facts.push(p.distance_m >= 1000 ? `${(p.distance_m / 1000).toFixed(1)} km` : `${p.distance_m} m`)
    if (p.hours) facts.push(String(p.hours).split(/\s+/)[0]) // the first opening range; the map has the rest
    return { id: p.id, rank: p.rank, name: p.name, address: p.address || '', meta: facts.join(' · '), gcj: p.gcj || null }
  })
  return { where, located: res.located, items }
}

module.exports = { location, view }
