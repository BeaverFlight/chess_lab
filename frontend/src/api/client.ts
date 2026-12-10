import { useCallback, useEffect, useState } from 'react'

export const message = (e: unknown) =>
  e instanceof Error ? e.message : String(e)
export async function api<T>(
  path: string,
  method = 'GET',
  body?: unknown,
): Promise<T> {
  const raw = body instanceof Blob
  let response: Response
  try {
    response = await fetch('/api' + path, {
      method,
      headers:
        body === undefined
          ? {}
          : { 'Content-Type': raw ? 'text/csv' : 'application/json' },
      body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
    })
  } catch {
    throw new Error('Нет связи с локальным сервером')
  }
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(
      typeof error.detail === 'string'
        ? error.detail
        : 'Ошибка сервера (' + response.status + ')',
    )
  }
  return response.headers.get('content-type')?.includes('json')
    ? response.json()
    : (response.text() as Promise<T>)
}
export function useData<T>(path: string) {
  const [revision, setRevision] = useState(0)
  const [state, set] = useState<{ path: string; data?: T; error?: string }>({
    path,
  })
  useEffect(() => {
    let active = true
    api<T>(path)
      .then((data) => {
        if (active) set({ path, data })
      })
      .catch((e) => {
        if (active) set({ path, error: message(e) })
      })
    return () => {
      active = false
    }
  }, [path, revision])
  const refresh = useCallback(() => setRevision((x) => x + 1), [])
  useEffect(() => {
    window.addEventListener('coach-applied', refresh)
    return () => window.removeEventListener('coach-applied', refresh)
  }, [refresh])
  return { ...(state.path === path ? state : {}), refresh }
}
export function download(
  name: string,
  text: string,
  type = 'text/plain;charset=utf-8',
) {
  const url = URL.createObjectURL(new Blob([text], { type }))
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
