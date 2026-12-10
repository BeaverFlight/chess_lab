import { useEffect, useState } from 'react'
import { api, message, useData } from '../api/client'
import type { Settings as Config } from '../types'
import { Header, Loading, Notice } from '../components/ui'
export default function Settings() {
  const { data, error } = useData<Config>('/settings'),
    [form, set] = useState<Config>(),
    [note, status] = useState('')
  useEffect(() => {
    if (data) set(data)
  }, [data])
  return (
    <>
      <Header
        title="Настройки"
        description="Профиль игрока и параметры локального UCI-движка."
      />
      {!form ? (
        <Loading error={error} />
      ) : (
        <form
          className="panel form measure"
          onSubmit={async (e) => {
            e.preventDefault()
            try {
              set(await api<Config>('/settings', 'PUT', form))
              status('Настройки сохранены')
            } catch (e) {
              status(message(e))
            }
          }}
        >
          <h2>Профиль и движок</h2>
          <label>
            Игровое имя
            <input
              value={form.username}
              onChange={(e) => set({ ...form, username: e.target.value })}
            />
            <small>
              Имя из PGN. Пустое поле включает статистику обеих сторон.
            </small>
          </label>
          <label>
            Исполняемый файл Stockfish
            <input
              required
              value={form.engine_path}
              onChange={(e) => set({ ...form, engine_path: e.target.value })}
            />
          </label>
          {(
            [
              ['quick_depth', 'Глубина первого прохода', 1, 24],
              ['deep_depth', 'Глубина уточнения', 2, 32],
              ['threads', 'Потоков на движок', 1, 8],
              ['hash_mb', 'Память хэша, МБ', 16, 1024],
              ['multipv', 'Число вариантов', 1, 5],
              ['quarantine_days', 'Карантин задач, дней', 0, 365],
              ['workers', 'Процессы пакетного анализа', 1, 4],
            ] as const
          ).map(([key, label, min, max]) => (
            <label key={key}>
              {label}
              <input
                type="number"
                required
                min={min}
                max={max}
                value={form[key]}
                onChange={(e) =>
                  set({ ...form, [key]: Number(e.target.value) })
                }
              />
            </label>
          ))}
          <button className="primary">Сохранить настройки</button>
          <Notice text={note} />
        </form>
      )}
    </>
  )
}
