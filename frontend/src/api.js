// Every request goes through here, so each screen gets the same readable
// error whether the server rejected the input, failed, or isn't running.
const UNREACHABLE =
  "Can't reach the server. Start the back end (python api.py), then try again."

export async function api(path, { method = 'GET', body } = {}) {
  let res
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: body && { 'Content-Type': 'application/json' },
      body: body && JSON.stringify(body),
    })
  } catch {
    throw new Error(UNREACHABLE)
  }
  const data = await res.json().catch(() => null)
  if (res.ok && data !== null) return data
  if (data?.error) throw new Error(data.error)
  // The dev proxy answers with a gateway status when the back end is down.
  if ([502, 503, 504].includes(res.status)) throw new Error(UNREACHABLE)
  throw new Error(`The server hit an error (${res.status}).`)
}
