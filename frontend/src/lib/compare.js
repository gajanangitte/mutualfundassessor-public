export function getBestIdx(values, higherIsBetter = true) {
  if (!values || values.length === 0) return -1
  const validIndexes = values
    .map((value, index) => ({ index, value: Number.parseFloat(value) }))
    .filter(item => Number.isFinite(item.value))
  if (validIndexes.length < 2) return -1

  let bestIdx = validIndexes[0].index
  for (const item of validIndexes.slice(1)) {
    const a = Number.parseFloat(values[bestIdx])
    const b = item.value
    if (higherIsBetter ? b > a : b < a) bestIdx = item.index
  }

  const best = Number.parseFloat(values[bestIdx])
  const allEqual = validIndexes.every(item => Math.abs(item.value - best) < 0.01)
  return allEqual ? -1 : bestIdx
}

export function normalizeMaxDrawdown(value) {
  const parsed = Number.parseFloat(value)
  return Number.isFinite(parsed) ? -Math.abs(parsed) : null
}

export function areScoresComparable(funds) {
  const categories = (funds || []).map(fund => fund.category)
  return categories.length > 1 && categories.every(Boolean) && new Set(categories).size === 1
}
