import { useEffect, useState } from 'react'
import { api, message, useData } from '../api/client'
import type { Settings as Config } from '../types'
import { Header, Loading, Notice } from '../components/ui'
import { EngineSettings } from '../components/EngineSettings'
export default function Settings() {
  const { data, error } = useData<Config>('/settings'),
    [form, set] = useState<Config>(),
    [note, status] = useState(''),
    [tab,setTab] = useState<'profile'|'engine'>('profile')
  useEffect(() => {
    if (data) set(data)
  }, [data])
  return (
    <>
      <Header
        title="Настройки"
        description="Профиль игрока и параметры локального UCI-движка."
      />
      <div className="flex flex-wrap gap-2 mb-4"><button className={tab==='profile'?'primary':''} onClick={()=>setTab('profile')}>Профиль и движок</button><button className={tab==='engine'?'primary':''} onClick={()=>setTab('engine')}>Вычислительное ядро и Бенчмарки</button></div>
      {!form ? (
        <Loading error={error} />
      ) : tab==='engine' ? <EngineSettings form={form} set={set}/> : (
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
          <label>Отдельный UCI-движок для спарринга
            <input value={form.sparring_engine_path} placeholder="По умолчанию — основной Stockfish" onChange={e => set({...form, sparring_engine_path:e.target.value})} />
          </label>
          {(
            [
              ['quick_depth', 'Глубина первого прохода', 1, 24],
              ['deep_depth', 'Глубина уточнения', 2, 32],
              ['threads', 'Потоков на движок', 1, 8],
              ['hash_mb', 'Память хэша, МБ', 16, 1024],
              ['multipv', 'Число вариантов при уточнении', 1, 5],
              [
                'position_time_limit',
                'Лимит поиска позиции, сек (0 — без мягкого лимита)',
                0,
                120,
              ],
              ['position_retry_limit', 'Дополнительные поиски при недостижении глубины (0–2)', 0, 2],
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
          <small>
            Пакет: MultiPV 2/3. Лимит применяется к каждой попытке; повтор на том же движке
            может увеличить общее время до (1 + число повторов) × лимит. При 0 секунд повторов нет.
            Изменения действуют для новых заданий.
          </small>
          <label className="check-label">
            <input type="checkbox" checked={form.legacy_cache_enabled}
              onChange={e => set({...form, legacy_cache_enabled:e.target.checked})} />
            Искать в старом кэше и переносить найденные оценки
          </label>
          <small>Отключение архивирует старые записи без удаления. Новый кэш продолжает работать.</small>
          <h2>Прямое подключение ИИ-тренера</h2>
          <label>
            Адрес API
            <input
              type="url"
              placeholder="http://localhost:11434/v1"
              value={form.llm_base_url}
              onChange={(e) => set({ ...form, llm_base_url: e.target.value })}
            />
          </label>
          <label>
            Модель
            <input
              value={form.llm_model}
              onChange={(e) => set({ ...form, llm_model: e.target.value })}
            />
          </label>
          <label>
            Ключ API
            <input
              type="password"
              autoComplete="off"
              value={form.llm_api_key}
              onChange={(e) => set({ ...form, llm_api_key: e.target.value })}
            />
          </label>
          <small>
            Для локальной Ollama достаточно адреса и имени установленной модели.
            Для Gemini укажите адрес его OpenAI-совместимого API.
          </small>
          <button className="primary">Сохранить настройки</button>
          <Notice text={note} />
        </form>
      )}
    </>
  )
}
