import { useState } from 'react'
import { api } from '../api'
import { count } from '../format'

// Pearson correlation coefficient between two equal-length numeric arrays.
function correlation(xs, ys) {
  const n = xs.length
  if (n < 2) return null
  const meanX = xs.reduce((a, b) => a + b, 0) / n
  const meanY = ys.reduce((a, b) => a + b, 0) / n
  let num = 0, denX = 0, denY = 0
  for (let i = 0; i < n; i++) {
    const dx = xs[i] - meanX
    const dy = ys[i] - meanY
    num += dx * dy
    denX += dx * dx
    denY += dy * dy
  }
  if (denX === 0 || denY === 0) return null
  return num / Math.sqrt(denX * denY)
}

function trendLabel(r) {
  if (r === null) return { text: 'Not enough variation in the data yet to see a pattern.', tone: 'neutral' }
  if (r >= 0.5) return { text: 'Weeks with higher usage have tended to have higher margins.', tone: 'positive' }
  if (r >= 0.2) return { text: 'Weeks with higher usage have leaned toward higher margins, though the pattern is mild.', tone: 'positive' }
  if (r <= -0.5) return { text: 'Weeks with higher usage have tended to have lower margins.', tone: 'negative' }
  if (r <= -0.2) return { text: 'Weeks with higher usage have leaned toward lower margins, though the pattern is mild.', tone: 'negative' }
  return { text: 'No clear relationship between usage and margin shows up in the data so far.', tone: 'neutral' }
}

export default function Insights() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function fetchInsights() {
    setLoading(true)
    setError('')
    try {
      const [variables, weeks] = await Promise.all([api('/variables'), api('/weeks')])

      if (variables.length === 0 || weeks.length < 2) {
        setData(null)
        setError('Add at least one item and 2 weeks of data to see patterns.')
        setLoading(false)
        return
      }

      const margins = weeks.map(w => w.margin)
      const sortedMargins = [...margins].sort((a, b) => a - b)
      // With an even number of weeks, the median is between the middle two.
      const mid = sortedMargins.length / 2
      const medianMargin =
        (sortedMargins[Math.floor(mid)] + sortedMargins[Math.ceil(mid) - 1]) / 2
      const hasSplit = weeks.some(w => w.margin > medianMargin) && weeks.some(w => w.margin <= medianMargin)

      const perVariable = variables.map((v, i) => {
        const usage = weeks.map(w => w.units[i])
        const overallMin = Math.min(...usage)
        const overallMax = Math.max(...usage)

        let topRange = null
        if (hasSplit) {
          const topUsage = weeks
            .filter(w => w.margin > medianMargin)
            .map(w => w.units[i])
          if (topUsage.length) {
            topRange = { min: Math.min(...topUsage), max: Math.max(...topUsage) }
          }
        }

        const r = correlation(usage, margins)

        return {
          name: v.name,
          overallMin,
          overallMax,
          topRange,
          trend: trendLabel(r),
        }
      })

      setData({ perVariable, weekCount: weeks.length })
    } catch (e) {
      setData(null)
      setError(e.message)
    }
    setLoading(false)
  }

  return (
    <section>
      <h2>Insights</h2>
      <p className="intro">
        How your usage has lined up with margin so far. These describe past weeks and aren't purchase targets.
      </p>
      <button type="button" onClick={fetchInsights} disabled={loading}>
        {loading ? 'Analyzing…' : 'Show insights'}
      </button>
      {error && <p className="error" role="alert">{error}</p>}

      {data && (
        <ul className="insights">
          {data.perVariable.map((v, i) => {
            const span = v.overallMax - v.overallMin
            // Keep the band visible and inside the track, even for one value.
            const width = v.topRange && span ? Math.max(((v.topRange.max - v.topRange.min) / span) * 100, 2) : 100
            const left = v.topRange && span ? Math.min(((v.topRange.min - v.overallMin) / span) * 100, 100 - width) : 0

            return (
              <li key={i}>
                <h3>{v.name}</h3>
                <p className={`trend ${v.trend.tone}`}>{v.trend.text}</p>

                <div className="range" aria-hidden="true">
                  <div className="range-track">
                    {v.topRange && (
                      <div className="range-band" style={{ left: `${left}%`, width: `${width}%` }} />
                    )}
                  </div>
                  <div className="range-ends">
                    <span>{count(v.overallMin)}</span>
                    <span>{count(v.overallMax)}</span>
                  </div>
                </div>

                <p className="caption">
                  Across {data.weekCount} weeks you used {count(v.overallMin)} to {count(v.overallMax)} units a week.
                  {v.topRange && (
                    <> In higher-margin weeks (yellow), it was {count(v.topRange.min)}
                      {v.topRange.max > v.topRange.min && <> to {count(v.topRange.max)}</>}.</>
                  )}
                </p>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
