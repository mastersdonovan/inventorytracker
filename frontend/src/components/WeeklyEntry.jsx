import { useState, useEffect } from 'react'
import { api } from '../api'
import { money, count } from '../format'
import RemoveButton from './RemoveButton'

export default function WeeklyEntry({ onAddItems }) {
  const [items, setItems] = useState(null)
  const [weeks, setWeeks] = useState([])
  const [units, setUnits] = useState([])
  const [margin, setMargin] = useState('')
  const [editIndex, setEditIndex] = useState(null)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    Promise.all([api('/variables'), api('/weeks')]).then(
      ([vars, recorded]) => {
        setItems(vars)
        setWeeks(recorded)
        setUnits(vars.map(() => ''))
      },
      e => setError(e.message),
    )
  }, [])

  function resetForm() {
    setEditIndex(null)
    setUnits(items.map(() => ''))
    setMargin('')
  }

  async function save(path, options, message) {
    setBusy(true)
    setError('')
    setStatus('')
    try {
      await api(path, options)
      setWeeks(await api('/weeks'))
      resetForm()
      setStatus(message)
    } catch (e) {
      setError(e.message)
    }
    setBusy(false)
  }

  function handleSubmit(e) {
    e.preventDefault()
    const editing = editIndex !== null
    save(
      editing ? `/weeks/${editIndex}` : '/weeks',
      {
        method: editing ? 'PUT' : 'POST',
        body: { units: units.map(Number), margin: Number(margin) },
      },
      editing ? `Updated week ${editIndex + 1}.` : `Added week ${weeks.length + 1}.`,
    )
  }

  function handleEdit(i) {
    setEditIndex(i)
    setUnits(weeks[i].units.map(String))
    setMargin(String(weeks[i].margin))
    setError('')
    setStatus('')
    document.getElementById('units-0').focus()
  }

  return (
    <section>
      <h2>Weekly Entry</h2>
      <p className="intro">How many units you used in a week, and the profit margin that week earned.</p>

      {error && <p className="error" role="alert">{error}</p>}

      {items?.length === 0 && (
        <div className="empty">
          <p>Add at least one item before recording a week.</p>
          <button type="button" onClick={onAddItems}>Add items</button>
        </div>
      )}

      {items?.length > 0 && (
        <>
          <form onSubmit={handleSubmit}>
            {items.map((v, i) => (
              <label key={i}>
                {v.name} (units)
                <input id={`units-${i}`} type="number" min="0" max="1000000" step="any" required
                  value={units[i] ?? ''}
                  onChange={e => setUnits(units.map((u, j) => (j === i ? e.target.value : u)))} />
              </label>
            ))}
            <label>
              Margin ($)
              <input type="number" min="-1000000000" max="1000000000" step="any" required
                value={margin} onChange={e => setMargin(e.target.value)} />
            </label>
            <div className="actions">
              <button type="submit" disabled={busy}>
                {editIndex !== null ? `Save week ${editIndex + 1}` : 'Add week'}
              </button>
              {editIndex !== null && (
                <button type="button" className="quiet" onClick={resetForm}>Cancel</button>
              )}
            </div>
          </form>

          <p className="status" role="status">{status}</p>

          {weeks.length === 0 ? (
            <p className="empty">No weeks recorded yet. Two are needed to calculate results.</p>
          ) : (
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Week</th>
                    {items.map((v, i) => <th key={i} className="num">{v.name}</th>)}
                    <th className="num">Margin</th>
                    <th><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  {weeks.map((w, i) => (
                    <tr key={`${i}-${weeks.length}`} className={editIndex === i ? 'editing' : ''}>
                      <td className="name">Week {i + 1}</td>
                      {w.units.map((u, j) => <td key={j} className="num">{count(u)}</td>)}
                      <td className="num">{money(w.margin)}</td>
                      <td className="row-actions">
                        <button type="button" className="quiet" aria-label={`Edit week ${i + 1}`}
                          onClick={() => handleEdit(i)}>Edit</button>
                        <RemoveButton label={`week ${i + 1}`} disabled={busy}
                          warning="This can't be undone."
                          onConfirm={() => save(`/weeks/${i}`, { method: 'DELETE' }, `Removed week ${i + 1}.`)} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  )
}
