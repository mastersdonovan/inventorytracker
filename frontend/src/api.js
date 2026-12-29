// Every request goes through here, so each screen gets the same readable
// error whether the server rejected the input or isn't running at all.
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
  if (!res.ok || data === null) throw new Error(data?.error || UNREACHABLE)
  return data
}
