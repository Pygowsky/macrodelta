import { useState } from 'react'
import { auth } from './api'
import { Brand } from './App'

export function Login({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await auth.login(password)
      // Ask again rather than trusting the login reply: this proves the browser kept the cookie.
      if ((await auth.status()).authenticated) return onDone()
      setError('The password is right, but this browser did not keep the session cookie. Allow cookies for this site and try again.')
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="login">
      <form onSubmit={submit}>
        <Brand />
        <p>Objective trade scouting and First Selection prep. This demo is private; enter the password you were given.</p>
        <label htmlFor="password">Demo password</label>
        <input id="password" type="password" autoComplete="current-password" autoFocus required maxLength={256} value={password} onChange={e => setPassword(e.target.value)} aria-invalid={error !== null} aria-describedby="login-error" />
        <p id="login-error" className="login-error" role="alert">{error}</p>
        <button type="submit" className="button primary" disabled={busy || !password}>{busy ? 'Checking…' : 'Open MacroDelta'}</button>
      </form>
    </main>
  )
}
