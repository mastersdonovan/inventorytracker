import { useState } from 'react'
import { api } from '../api'
import { money, count } from '../format'

export default function Results() {
  const [results, setResults] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function fetchResults() {
    setLoading(true)
    setError('')
    try {
      setResults((await api('/results')).variables)
    } catch (e) {
      setResults(null)
      setError(e.message)
    }
    setLoading(false)
  }

  const total = results?.reduce((sum, v) => sum + v.weekly * v.unit_cost, 0)

  return (
    <section>
      <h2>Results</h2>
      <p className="intro">How much to buy, based on your recorded weeks. Higher-margin weeks count for more.</p>
      <button type="button" onClick={fetchResults} disabled={loading}>
        {loading ? 'Calculating…' : 'Calculate purchase'}
      </button>
      {error && <p className="error" role="alert">{error}</p>}

      {results && (
        <>
          <ul className="shelf">
            {results.map((v, i) => (
              <li className="tag" key={i}>
                <h3>{v.name}</h3>
                <p className="tag-qty">
                  <strong>{count(v.weekly)}</strong> units a week
                </p>
                <dl>
                  <div><dt>Per day</dt><dd>{count(v.daily)}</dd></div>
                  <div><dt>Per month</dt><dd>{count(v.monthly)}</dd></div>
                  <div><dt>Unit cost</dt><dd>{money(v.unit_cost)}</dd></div>
                  <div><dt>Weekly cost</dt><dd>{money(v.weekly * v.unit_cost)}</dd></div>
                </dl>
              </li>
            ))}
          </ul>
          <p className="total">
            Estimated weekly cost <strong>{money(total)}</strong>
          </p>
        </>
      )}
    </section>
  )
}
