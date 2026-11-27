// Plot coordinates in a 3:1 responsive box. Keeping the aspect ratio fixed makes CSS line
// segments meet at their data points on any phone, without a canvas or external library.
function plotParts(parts) {
  return (parts || []).map((part) => {
    if (part.type !== 'line') return part
    const points = part.points || []
    const segments = points.slice(1).map((point, i) => {
      const x = i * 100 / (points.length - 1)
      const y = 100 - points[i].y
      const dx = 100 / (points.length - 1)
      const dy = (points[i].y - point.y) / 3
      return { x, y, width: Math.sqrt(dx * dx + dy * dy), angle: Math.atan2(dy, dx) * 180 / Math.PI }
    })
    return Object.assign({}, part, { segments })
  })
}
module.exports = { plotParts }
