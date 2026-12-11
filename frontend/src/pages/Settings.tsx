import { useEffect, useState } from 'react'
import { api, message, useData } from '../api/client'
import type { Settings as Config } from '../types'
import { Header, Loading, Notice } from '../components/ui'
import { EngineSettings } from '../components/EngineSettings'

const tabs = [
  ['profile','Профиль и интеграции','Игровое имя, путь к движку и ИИ'],
  ['resources','Вычислительные ресурсы','Процессы, потоки, память и состояние ядра'],
  ['analysis','Профили анализа','Глубины, MultiPV, лимиты и правила уточнения'],
  ['benchmarks','Бенчмарки и кэш','Сравнение скорости, история и обслуживание кэша'],
] as const
type Tab = typeof tabs[number][0]
type NumericKey = {[K in keyof Config]: NonNullable<Config[K]> extends number ? K : never}[keyof Config]

export default function Settings() {
  const {data,error}=useData<Config>('/settings')
  const [form,set]=useState<Config>(), [note,setNote]=useState(''), [tab,setTab]=useState<Tab>('profile')
  useEffect(()=>{if(data)set(data)},[data])
  function numeric(key:NumericKey,label:string,min:number,max:number,help?:string) {
    if(!form)return null
    return <label key={key}>{label}
      <input type="number" required min={min} max={max}
        value={form[key]??form.deep_depth} onChange={e=>set({...form,[key]:Number(e.target.value)})}/>
      {help&&<small>{help}</small>}
    </label>
  }
  async function save() {
    if(!form)return
    try{set(await api<Config>('/settings','PUT',form));setNote('Настройки сохранены. Новые задания используют обновлённые параметры.')}
    catch(e){setNote(message(e))}
  }
  return <>
    <Header title="Настройки" description="Управление анализом партий и локальным Stockfish."/>
    <nav aria-label="Разделы настроек" className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-2 mb-4">
      {tabs.map(([id,title,description])=><button key={id} type="button"
        aria-pressed={tab===id} className={tab===id?'primary':''} onClick={()=>{setTab(id);setNote('')}}
        style={{display:'flex',flexDirection:'column',alignItems:'flex-start',whiteSpace:'normal',textAlign:'left',padding:12}}>
        <strong>{title}</strong><small>{description}</small>
      </button>)}
    </nav>
    {!form?<Loading error={error}/>:tab==='resources'||tab==='benchmarks'?
      <EngineSettings key={tab} form={form} set={set} section={tab}/>:
      <form className="panel form measure" onSubmit={e=>{e.preventDefault();void save()}}>
        {tab==='profile'?<>
          <h2>Игрок</h2>
          <label>Игровое имя<input value={form.username} onChange={e=>set({...form,username:e.target.value})}/>
            <small>Имя из PGN. Пустое поле включает статистику обеих сторон.</small></label>
          {numeric('quarantine_days','Карантин задач, дней',0,365)}
          <h2>Шахматные движки</h2>
          <label>Исполняемый файл Stockfish<input required value={form.engine_path} onChange={e=>set({...form,engine_path:e.target.value})}/></label>
          <label>Отдельный UCI-движок для спарринга<input value={form.sparring_engine_path}
            placeholder="По умолчанию — основной Stockfish" onChange={e=>set({...form,sparring_engine_path:e.target.value})}/></label>
          <h2>Maia Chess (опционально)</h2>
          <p>Человекоподобный движок: lc0 и файл весов Maia. Stockfish остаётся движком объективного анализа.</p>
          <label>Исполняемый файл lc0<input value={form.maia_engine_path ?? ''} placeholder="/usr/bin/lc0" onChange={e=>set({...form,maia_engine_path:e.target.value})}/></label>
          <label>Файл весов Maia<input value={form.maia_weights_path ?? ''} placeholder="/путь/maia-1300.pb.gz" onChange={e=>set({...form,maia_weights_path:e.target.value})}/></label>
          <button type="button" onClick={async()=>{setNote('Проверка lc0…');try{const r=await api<{available:boolean;reason:string|null;moves:{uci:string;probability:number}[]}>('/maia/check','POST',{maia_engine_path:form.maia_engine_path ?? '',maia_weights_path:form.maia_weights_path ?? ''});setNote(r.available?'Maia отвечает. '+(r.reason||r.moves.map(m=>m.uci+' '+(m.probability*100).toFixed(1)+'%').join(' · ')):'Maia недоступна. '+r.reason+' Для спарринга используется запасной движок.')}catch(e){setNote(message(e))}}}>Проверить Maia</button>
          <h2>Подключение ИИ-тренера</h2>
          <label>Адрес API<input type="url" placeholder="http://localhost:11434/v1" value={form.llm_base_url} onChange={e=>set({...form,llm_base_url:e.target.value})}/></label>
          <label>Модель<input value={form.llm_model} onChange={e=>set({...form,llm_model:e.target.value})}/></label>
          <label>Ключ API<input type="password" autoComplete="off" value={form.llm_api_key} onChange={e=>set({...form,llm_api_key:e.target.value})}/></label>
          <small>Для локальной Ollama достаточно адреса и имени модели.</small>
        </>:<>
          <h2>Двухпроходный анализ</h2>
          <p>Общие глубины для стандартного, адаптивного и диагностического режимов. Это реальные цели поиска, а не жёстко заданные пресеты.</p>
          <button type="button" onClick={()=>set({...form,quick_depth:16,deep_depth:20,quick_multipv:2,deep_multipv:3,refine_all:false})}>Установить 16/20 · MultiPV 2/3</button>
          {numeric('quick_depth','Первый проход: глубина',1,31,'Все позиции партии.')}
          {numeric('quick_multipv','Первый проход: MultiPV',1,5)}
          {numeric('deep_depth','Второй проход: глубина',2,32,'Должна быть выше глубины первого прохода.')}
          {numeric('deep_multipv','Второй проход: MultiPV',1,5)}
          <label className="check-label"><input type="checkbox" checked={form.refine_all}
            onChange={e=>set({...form,refine_all:e.target.checked})}/> Уточнять все ходы в стандартном режиме</label>
          <small>Выключено: второй проход только при подозрительных ходах (потеря ≥ 80 сп, ≥ 5 п.п. вероятности победы или матовая оценка). Включено: каждый ход сравнивается и на второй глубине.</small>
          {form.deep_depth<=form.quick_depth&&<Notice text="Глубина второго прохода должна быть больше первой."/>}
          <h2>Адаптивный режим</h2>
          <p>Начальная и предельная глубина берутся из двухпроходного профиля: {form.quick_depth} → {form.deep_depth}. Углубление требует конкретного основания.</p>
          {numeric('adaptive_volatility_cp','Размах оценки для уточнения, сп',1,500,'Если оценка колеблется сильнее этого порога.')}
          {numeric('adaptive_gap_cp','Критический разрыв между вариантами, сп',1,1000,'Разрыв не меньше порога свидетельствует о важности точного хода.')}
          {numeric('adaptive_recent_depths','Окно недавней смены лучшего хода, глубин',1,10)}
          <small>Скачок оценки после хода также запускает уточнение. Отсутствие трассы у старого кэша само по себе не требует повторного поиска.</small>
          <h2>Однопроходные профили</h2>
          {numeric('fast_depth','Быстрый: глубина',1,32)}
          {numeric('fast_multipv','Быстрый: MultiPV',1,5)}
          {numeric('research_depth','Исследовательский: глубина',1,32)}
          {numeric('research_multipv','Исследовательский: MultiPV',1,5)}
          <h2>Интерактивная доска</h2>
          {numeric('live_depth','Глубина анализа на доске',1,32,'Если отдельная глубина ещё не задана, используется глубина второго прохода.')}
          {numeric('multipv','MultiPV на доске',1,5)}
          <h2>Ограничения пакетного поиска</h2>
          {numeric('position_time_limit','Мягкий лимит одной попытки, секунд',0,120,'0 — без мягкого лимита; аварийный тайм-аут остаётся.')}
          {numeric('position_retry_limit','Дополнительные попытки',0,2,'Если глубина не достигнута. Общий бюджет может составить (1 + повторы) × лимит.')}
          <small>Глубина — цель, а не гарантия: при ограничении времени Stockfish может закончить поиск раньше. Настройки фиксируются при запуске пакета; возобновление сохраняет его профиль.</small>
        </>}
        <button className="primary" disabled={form.deep_depth<=form.quick_depth}>Сохранить настройки</button>
        <Notice text={note}/>
      </form>}
  </>
}
