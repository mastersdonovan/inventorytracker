import { useState } from 'react'

// Removing can't be undone, so it takes a second, deliberate click.
export default function RemoveButton({ label, warning, onConfirm, disabled }) {
  const [asking, setAsking] = useState(false)

  if (!asking) {
    return (
      <button type="button" className="quiet" disabled={disabled}
        aria-label={`Remove ${label}`} onClick={() => setAsking(true)}>
        Remove
      </button>
    )
  }
  return (
    <span className="confirm">
      <span>{warning}</span>
      <button type="button" className="danger" disabled={disabled}
        onClick={() => { setAsking(false); onConfirm() }}>
        Remove {label}
      </button>
      <button type="button" className="quiet" autoFocus onClick={() => setAsking(false)}>
        Keep
      </button>
    </span>
  )
}
