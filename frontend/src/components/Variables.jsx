import { useState, useEffect } from 'react'
import { api } from '../api'
import { money } from '../format'
import RemoveButton from './RemoveButton'

export default function Variables() {
  const [items, setItems] = useState(null)
  const [name, setName] = useState('')
  const [unitCost, setUnitCost] = useState('')
  const [editIndex, setEditIndex] = useState(null)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api('/variables').then(setItems, e => setError(e.message))
  }, [])

  function resetForm() {
    setEditIndex(null)
    setName('')
    setUnitCost('')
  }

  // Runs a change, then shows the list the server sends back.
  async function save(path, options, message) {
    setBusy(true)
    setError('')
    setStatus('')
    try {
      setItems(await api(path, options))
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
      editing ? `/variables/${editIndex}` : '/variables',
      { method: editing ? 'PUT' : 'POST', body: { name, unit_cost: Number(unitCost) } },
      `${editing ? 'Updated' : 'Added'} ${name.trim()}.`,
    )
  }

  function handleEdit(i) {
    setEditIndex(i)
    setName(items[i].name)
    setUnitCost(String(items[i].unit_cost))
    setError('')
    setStatus('')
    document.getElementById('item-name').focus()
  }

  return (
    <section>
      <h2>Items</h2>
      <p className="intro">Everything you restock, with what one unit costs you.</p>

      <form onSubmit={handleSubmit}>
        <label className="wide">
          Item name
          <input id="item-name" value={name} maxLength={100} required
            onChange={e => setName(e.target.value)} />
        </label>
        <label>
          Unit cost ($)
          <input type="number" value={unitCost} min="0" max="1000000" step="any" required
            onChange={e => setUnitCost(e.target.value)} />
        </label>
        <div className="actions">
          <button type="submit" disabled={busy}>
            {editIndex !== null ? 'Save item' : 'Add item'}
          </button>
          {editIndex !== null && (
            <button type="button" className="quiet" onClick={resetForm}>Cancel</button>
          )}
        </div>
      </form>

      {error && <p className="error" role="alert">{error}</p>}
      <p className="status" role="status">{status}</p>

      {items?.length === 0 && <p className="empty">No items yet. Add your first one above.</p>}
      {items?.length > 0 && (
        <div className="scroll">
          <table>
            <thead>
              <tr><th>Item</th><th className="num">Unit cost</th><th><span className="sr-only">Actions</span></th></tr>
            </thead>
            <tbody>
              {items.map((v, i) => (
                // Rows are addressed by position, so the key resets a pending
                // confirmation when a row's contents change.
                <tr key={`${i}-${items.length}`} className={editIndex === i ? 'editing' : ''}>
                  <td className="name">{v.name}</td>
                  <td className="num">{money(v.unit_cost)}</td>
                  <td className="row-actions">
                    <button type="button" className="quiet" aria-label={`Edit ${v.name}`}
                      onClick={() => handleEdit(i)}>Edit</button>
                    <RemoveButton label={v.name} disabled={busy}
                      warning={items.length === 1
                        ? 'This also deletes every recorded week.'
                        : 'This also deletes its weekly history.'}
                      onConfirm={() => save(`/variables/${i}`, { method: 'DELETE' }, `Removed ${v.name}.`)} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
