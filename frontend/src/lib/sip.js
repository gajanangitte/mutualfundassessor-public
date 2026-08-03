/**
 * Systematic Investment Plan (SIP) projection math.
 *
 * Extracted into a pure function so it can be unit tested and shared by the
 * Tools page and the standalone /sip-calculator landing page. The month-by-month
 * compounding here mirrors the calculation the app has always used.
 *
 * @param {Object} params
 * @param {number} params.sip    Monthly contribution in rupees.
 * @param {number} params.ret    Expected annual return, as a percentage (e.g. 12).
 * @param {number} params.years  Investment horizon in years.
 * @param {number} [params.stepUp=0] Annual step-up applied to the monthly contribution, as a percentage.
 * @returns {{ totalInvested:number, corpusNoStep:number, corpusWithStep:number, wealthGained:number, lumpsumCorpus:number, chartData:Array<{year:number,value:number}> }}
 */
export function computeSip({ sip, ret, years, stepUp = 0 }) {
  const monthlySip = Number(sip) || 0
  const annualReturn = Number(ret) || 0
  const period = Math.max(1, Math.floor(Number(years) || 1))
  const stepUpPct = Number(stepUp) || 0

  const monthlyRate = (annualReturn / 100) / 12
  let totalInvested = 0
  let corpusNoStep = 0
  let corpusWithStep = 0
  let currentSip = monthlySip
  const chartData = []

  for (let yr = 1; yr <= period; yr++) {
    for (let m = 0; m < 12; m++) {
      totalInvested += currentSip
      corpusNoStep = (corpusNoStep + monthlySip) * (1 + monthlyRate)
      corpusWithStep = (corpusWithStep + currentSip) * (1 + monthlyRate)
    }
    chartData.push({ year: yr, value: Math.round(corpusWithStep) })
    currentSip = Math.round(currentSip * (1 + stepUpPct / 100))
  }

  const lumpsumCorpus = totalInvested * Math.pow(1 + annualReturn / 100, period)

  return {
    totalInvested: Math.round(totalInvested),
    corpusNoStep: Math.round(corpusNoStep),
    corpusWithStep: Math.round(corpusWithStep),
    wealthGained: Math.round(corpusWithStep - totalInvested),
    lumpsumCorpus: Math.round(lumpsumCorpus),
    chartData,
  }
}
