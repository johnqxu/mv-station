import { useState, type FormEvent } from 'react'
import { Layers, Lock } from 'lucide-react'

interface LoginScreenProps {
  onLogin: (username: string, password: string) => Promise<void>
}

export function LoginScreen({ onLogin }: LoginScreenProps) {
  const [username, setUsername] = useState('john')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (!username.trim() || !password) return
    setSubmitting(true)
    setError(null)
    try {
      await onLogin(username.trim(), password)
    } catch (err) {
      setError(err instanceof Error ? err.message : '认证失败，请重试。')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas p-6 text-ink">
      <div className="w-full max-w-sm rounded-lg border border-hairline bg-console p-6 shadow-2xl">
        <div className="mb-5 flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded bg-amber-cinema/15 text-amber-cinema">
            <Layers className="h-4 w-4" />
          </div>
          <div>
            <h1 className="text-base font-semibold text-ink">MV 导演台</h1>
            <p className="text-xs text-muted">公网访问安全认证</p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label className="mb-1.5 block text-xs text-muted">用户名</label>
            <input
              type="text"
              autoComplete="username"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full rounded border border-hairline bg-canvas px-3 py-2 text-sm text-ink focus:border-amber-cinema focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs text-muted">密码</label>
            <input
              type="password"
              autoComplete="current-password"
              required
              autoFocus
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="输入访问密码"
              className="w-full rounded border border-hairline bg-canvas px-3 py-2 text-sm text-ink placeholder:text-slate-600 focus:border-amber-cinema focus:outline-none"
            />
          </div>

          {error && (
            <div className="rounded border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting || !username.trim() || !password}
            className="flex w-full items-center justify-center gap-1.5 rounded bg-amber-cinema py-2 text-xs font-semibold text-canvas transition hover:brightness-110 disabled:opacity-45"
          >
            <Lock className="h-3.5 w-3.5" />
            {submitting ? '正在验证...' : '登录工作台'}
          </button>
        </form>
      </div>
    </div>
  )
}
