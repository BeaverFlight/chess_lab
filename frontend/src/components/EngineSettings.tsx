import { useEffect, useRef, useState } from 'react'
import { api, message } from '../api/client'
import type { Settings } from '../types'
import { Notice } from './ui'

type Slot = { id:number; threads:number; hash_mb:number; priority:number|null; active:boolean;
  runtime?:{pid:number;name:string}|null; affinity?:string|null }
type Status = { logical_cpus:number; max_total_threads:number; total_threads:number; total_hash_mb:number;
  queue:Record<string,number>; slots:Slot[] }
type Cache = { entries:number; protected:number; legacy:number; pv_hints:number; payload_bytes:number }
type Benchmark = { id:number; name:string; cache_mode:string; sample_size:number; total_time_ms:number;
  avg_nps:number; positions_per_min:number; config:{workers:number;threads_per_worker:number;hash_mb_per_worker:number;depth:number; multipv:number};
  details:{source:string;depth:number}[] }
type Props = {form:Settings; set:(form:Settings)=>void; section:'resources'|'benchmarks'}
export function EngineSettings({form,set,section}:Props) {
  const [status,setStatus] = useState<Status>(), [cache,setCache] = useState<Cache>()
  const [history,setHistory] = useState<Benchmark[]>([]), [note,setNote] = useState('')
  const [mode,setMode] = useState<'cold'|'warm'>('cold'), [depth,setDepth] = useState(12)
  const [benchWorkers,setBenchWorkers]=useState(form.workers), [benchThreads,setBenchThreads]=useState(form.threads)
  const [benchHash,setBenchHash]=useState(form.hash_mb), [benchPv,setBenchPv]=useState(2)
  const [progress,setProgress] = useState({done:0,total:12}), [busy,setBusy] = useState(false)
  const controller = useRef<AbortController|null>(null)
  async function refresh() {
    const [s,c,h] = await Promise.all([api<Status>('/engine/scheduler/status'),api<Cache>('/engine/cache/stats'),api<Benchmark[]>('/engine/benchmarks')])
    setStatus(s);setCache(c);setHistory(h)
  }
  useEffect(()=>{
    let mounted = true
    const poll = async () => {try{if(mounted) await refresh()}catch(e){if(mounted)setNote(message(e))}}
    void poll()
    const id = window.setInterval(poll,2000)
    return ()=>{mounted=false;window.clearInterval(id);controller.current?.abort()}
  },[])
  async function save() {
    try {set(await api<Settings>('/settings','PUT',form));setNote('Настройки сохранены. Пул обновится после текущих запросов.');await refresh()}
    catch(e){setNote(message(e))}
  }
  async function compact() {
    try {const result=await api<{deleted:number}>('/engine/cache/compact','POST');setNote('Удалено избыточных записей: '+result.deleted);await refresh()}
    catch(e){setNote(message(e))}
  }
  async function benchmark() {
    const abort = new AbortController();controller.current=abort;setBusy(true);setProgress({done:0,total:12});setNote('')
    try {
      const response=await fetch('/api/engine/benchmarks/run',{method:'POST',headers:{'Content-Type':'application/json'},signal:abort.signal,
        body:JSON.stringify({name:'Stockfish',workers:benchWorkers,threads_per_worker:benchThreads,
          hash_mb_per_worker:benchHash,depth,multipv:benchPv,cache_mode:mode})})
      if(!response.ok) {const error=await response.json();throw new Error(error.detail||'Ошибка запуска бенчмарка')}
      if(!response.body) throw new Error('Нет потока прогресса')
      const reader=response.body.getReader(),decoder=new TextDecoder()
      let buffer=''
      for(;;){
        const {value,done}=await reader.read()
        if(done)break
        buffer+=decoder.decode(value,{stream:true})
        let split:number
        while((split=buffer.indexOf('\n\n'))>=0){
          const frame=buffer.slice(0,split);buffer=buffer.slice(split+2)
          for(const line of frame.split('\n')){
            if(!line.startsWith('data: '))continue
            const event=JSON.parse(line.slice(6))
            if(event.error)throw new Error(event.error)
            if(typeof event.done==='number')setProgress({done:event.done,total:event.total})
            if(event.result)setNote('Бенчмарк завершён')
          }
        }
      }
      await refresh()
    }catch(e){setNote(abort.signal.aborted?'Бенчмарк отменён':message(e))}
    finally{abort.abort();controller.current=null;setBusy(false)}
  }
  const cpus=status?.logical_cpus
  const limit=Math.min(form.max_total_threads,cpus??form.max_total_threads)
  const requested=1+form.workers*form.threads
  const effectiveThreads=Math.min(form.threads,Math.max(1,limit-1))
  const effectiveWorkers=Math.min(form.workers,Math.floor((limit-1)/effectiveThreads))
  return <div className="grid gap-4">
    {section==='resources'&&<><section className="panel form">
      <h2>Бюджет вычислений</h2>
      <small>Эти параметры управляют ресурсами, а не глубиной анализа. Глубины находятся в разделе «Профили анализа».</small>
      <p>Логические CPU: {cpus??'—'} · один поток зарезервирован для интерактивной доски.</p>
      {([['workers','Фоновые процессы',1,4,1],['threads','Потоки на процесс',1,8,1],
        ['hash_mb','Hash на процесс, МиБ',16,1024,16],['max_total_threads','Общий предел UCI-потоков',1,Math.max(cpus??1,form.max_total_threads),1]] as const)
        .map(([key,label,min,max,step])=><label key={key}>{label}: {form[key]}
          <input type="range" min={min} max={max} step={step} value={form[key]}
            onChange={e=>set({...form,[key]:Number(e.target.value)})}/></label>)}
      <strong>Запрошено потоков: {requested} / {limit} · Общий Hash: {((form.workers+1)*form.hash_mb/1024).toFixed(2)} ГиБ</strong>
      <progress max={limit} value={Math.min(limit,requested)}/>
      <small>Расчёт бюджета, не число системных потоков ОС. Эффективно: 1 + {effectiveWorkers} × {effectiveThreads}.</small>
      {requested>limit&&<Notice text="Запрошенный бюджет превышен; фоновые процессы будут ограничены."/>}
      <button className="primary" onClick={save}>Сохранить бюджет</button>
    </section>
    <section className="panel">
      <h2>Диспетчер Stockfish</h2>
      <p>Распределено потоков: {status?.total_threads??'—'} · Hash: {status?.total_hash_mb??'—'} МиБ</p>
      <p>Очереди: {['Доска','ИИ и тренировки','Партии','Уточнения'].map((v,i)=>v+' P'+i+': '+(status?.queue[i]??'—')).join(' · ')}</p>
      {status?.slots.map(s=><p key={s.id}>{s.id===0?'Интерактивный слот':'Воркер '+s.id} · {s.active?'Работает':'Свободен'} · {s.threads} поток(ов) · {s.hash_mb} МиБ
        {s.runtime?' · PID '+s.runtime.pid:''}{s.priority!==null?' · P'+s.priority:''}</p>)}
    </section></>}
    {section==='benchmarks'&&<><section className="panel form">
      <h2>Кэш оценок</h2>
      <p>Записей: {cache?.entries??'—'} · Защищено: {cache?.protected??'—'} · Старый кэш: {cache?.legacy??'—'} · PV-подсказки: {cache?.pv_hints??'—'}</p>
      <button onClick={compact}>Компактифицировать кэш</button>
      <label className="check-label"><input type="checkbox" checked={form.legacy_cache_enabled}
        onChange={e=>set({...form,legacy_cache_enabled:e.target.checked})}/> Искать и переносить совместимые оценки из старого кэша</label>
      <small>Отключение не удаляет накопленные записи.</small>
      <button onClick={save}>Сохранить настройки кэша</button>
    </section>
    <section className="panel form">
      <h2>Лаборатория бенчмарков</h2>
      <small>12 фиксированных позиций. Холодный режим сбрасывает Hash и обходит SQLite. Прогретый использует существующие оценки.</small>
      <label>Режим<select value={mode} onChange={e=>setMode(e.target.value as 'cold'|'warm')}><option value="cold">Холодный кэш</option><option value="warm">Прогретый кэш</option></select></label>
      <small>Параметры ниже относятся только к тестовому прогону и не изменяют рабочие настройки.</small>
      <label>Фоновые процессы<input type="number" min={1} max={4} value={benchWorkers} disabled={busy} onChange={e=>setBenchWorkers(Number(e.target.value))}/></label>
      <label>Потоки на процесс<input type="number" min={1} max={8} value={benchThreads} disabled={busy} onChange={e=>setBenchThreads(Number(e.target.value))}/></label>
      <label>Hash на процесс, МиБ<input type="number" min={16} max={1024} value={benchHash} disabled={busy} onChange={e=>setBenchHash(Number(e.target.value))}/></label>
      <label>MultiPV<input type="number" min={1} max={5} value={benchPv} disabled={busy} onChange={e=>setBenchPv(Number(e.target.value))}/></label>
      <label>Глубина: {depth}<input type="range" min={2} max={24} value={depth} disabled={busy} onChange={e=>setDepth(Number(e.target.value))}/></label>
      {1+benchWorkers*benchThreads>limit&&<Notice text="Конфигурация бенчмарка превышает общий предел UCI-потоков."/>}
      <button disabled={busy||1+benchWorkers*benchThreads>limit||benchWorkers<1||benchWorkers>4||benchThreads<1||benchThreads>8||benchHash<16||benchHash>1024||benchPv<1||benchPv>5} onClick={benchmark}>Запустить бенчмарк</button>
      {busy&&<><progress max={progress.total} value={progress.done}/><p>{progress.done} / {progress.total}</p><button onClick={()=>controller.current?.abort()}>Отменить</button></>}
      <div style={{overflowX:'auto'}}><table><thead><tr><th>Прогон</th><th>Конфигурация</th><th>Глубина</th><th>Время, с</th><th>NPS</th><th>Позиций/мин</th><th>Попадания</th></tr></thead>
      <tbody>{history.map(h=><tr key={h.id}><td>№{h.id} · {h.cache_mode==='cold'?'Холодный':'Прогретый'}</td>
        <td>{h.config.workers} × {h.config.threads_per_worker} · {h.config.hash_mb_per_worker} МиБ</td><td>{h.config.depth}</td>
        <td>{(h.total_time_ms/1000).toFixed(2)}</td><td>{h.avg_nps?Math.round(h.avg_nps).toLocaleString('ru-RU'):'—'}</td>
        <td>{h.positions_per_min.toFixed(1)}<progress max={Math.max(...history.map(x=>x.positions_per_min),1)} value={h.positions_per_min}/></td>
        <td>{h.details.filter(d=>d.source==='cache').length}/{h.sample_size}</td></tr>)}</tbody></table></div>
    </section>
    </>}
    <Notice text={note}/>
  </div>
}
