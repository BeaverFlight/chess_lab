import { useState } from 'react'
import { api, message } from '../api/client'
import { Notice } from './ui'
import type { Move } from '../types'
const tags = [
  'Туннельное зрение',
  'Цейтнот',
  'Автопилот',
  'Не посчитал защиты',
  'Нет плана',
  'Плохой размен',
  'Тильт',
]
export function BlindNote({
  id,
  move,
  saved,
}: {
  id: number
  move: Move
  saved: () => void
}) {
  const [comment, setComment] = useState(move.user_comment),
    [selected, setSelected] = useState(move.psych_tags),
    [note, setNote] = useState('')
  return (
    <section className="panel form">
      <h2>Свой разбор · {move.san}</h2>
      <textarea
        aria-label="Заметка игрока"
        value={comment}
        onChange={(e) => setComment(e.target.value)}
      />
      <div className="toolbar">
        {tags.map((t) => (
          <button
            key={t}
            aria-pressed={selected.includes(t)}
            className={selected.includes(t) ? 'primary' : ''}
            onClick={() =>
              setSelected((prev) =>
                prev.includes(t) ? prev.filter((x) => x !== t) : [...prev, t],
              )
            }
          >
            {t}
          </button>
        ))}
      </div>
      <button
        onClick={async () => {
          try {
            await api(
              '/games/' + id + '/moves/' + move.ply + '/note',
              'PATCH',
              { user_comment: comment, psych_tags: selected },
            )
            setNote('Метка сохранена')
            saved()
          } catch (e) {
            setNote(message(e))
          }
        }}
      >
        Сохранить разбор хода
      </button>
      <Notice text={note} />
    </section>
  )
}
