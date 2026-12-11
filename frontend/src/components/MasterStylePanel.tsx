import {useEffect,useState} from 'react'
import {api,message} from '../api/client'
import {Notice} from './ui'

interface MasterStatus{status:string;done_games:number;total_games:number;checked_positions:number;skipped_positions:number;choice_points:number;current_master?:string;current_game?:string;current_ply?:number;total_plies?:number;error?:string;masters:{name:string;label_ru:string;available_games:number;analyzed_games:number;n_choice_points:number;dimensions:Record<string,number|null>;axis_n:Record<string,number>;description:string|null}[]}
export function MasterStylePanel({refresh,axes}:{refresh:()=>void;axes:{key:string;left:string;right:string}[]}){
 const [status,setStatus]=useState<MasterStatus>(),[name,setName]=useState(''),[depth,setDepth]=useState(16),[pv,setPv]=useState(3),[error,setError]=useState(''),[busy,setBusy]=useState(false)
 const running=status?.status==='running'
 useEffect(()=>{
   let active=true
   let previous=''
   const poll=async()=>{try{const next=await api<MasterStatus>('/dna/masters');if(!active)return;setStatus(next);setError('');if(previous==='running'&&next.status!=='running')refresh();previous=next.status}catch(e){if(active)setError(message(e))}}
   void poll()
   const timer=window.setInterval(poll,1500)
   return()=>{active=false;window.clearInterval(timer)}
 },[refresh])
 async function action(cancel=false){
   setBusy(true)
   try{const next=await api<MasterStatus>(cancel?'/dna/masters/cancel':'/dna/masters/start','POST',cancel?undefined:{names:name?[name]:[],depth,multipv:pv});setStatus(next);setError('');if(cancel)refresh()}
   catch(e){setError(message(e))}finally{setBusy(false)}
 }
 return <>
  <div className="dna-filter"><label>Мастер<select value={name} onChange={e=>setName(e.target.value)} disabled={running||busy}><option value="">Все мастера библиотеки</option>{status?.masters.map(m=><option key={m.name} value={m.name}>{m.label_ru} ({m.available_games})</option>)}</select></label>
  <label>Глубина<input type="number" min={2} max={32} value={depth} disabled={running||busy} onChange={e=>setDepth(Number(e.target.value))}/></label>
  <label>MultiPV<input type="number" min={2} max={5} value={pv} disabled={running||busy} onChange={e=>setPv(Number(e.target.value))}/></label>
  {running?<button className="btn" disabled={busy} onClick={()=>action(true)}>Остановить</button>:<button className="btn primary" disabled={busy||!status||!Number.isInteger(depth)||depth<2||depth>32||!Number.isInteger(pv)||pv<2||pv>5} onClick={()=>action()}>Рассчитать / продолжить</button>}
  </div>
  <p className="muted">Завершённые партии и оценки сохраняются. Используется общий планировщик Stockfish с низким приоритетом; повторный запуск с теми же параметрами использует кэш.</p>
  {error&&<Notice text={error}/>}
  {status&&status.status!=='idle'&&<div className="dna-job"><strong>{({running:'Расчёт выполняется',completed:'Расчёт завершён',completed_with_gaps:'Завершено с пропусками — повторите с меньшей глубиной или увеличьте лимит поиска',cancelled:'Расчёт остановлен',failed:'Ошибка расчёта'} as Record<string,string>)[status.status]??status.status}</strong>
    <progress value={status.done_games} max={Math.max(1,status.total_games)}/><p>{status.done_games}/{status.total_games} партий обработано · {status.checked_positions} проверенных позиций · {status.choice_points} решений · пропусков {status.skipped_positions}</p>
    {running&&<p>{status.current_master} · {status.current_game} · полуход {status.current_ply}/{status.total_plies}</p>}{status.error&&<Notice text={status.error}/>}
  </div>}
  <div className="dna-master-list">{status?.masters.map(m=><details key={m.name} className="dna-master"><summary><strong>{m.label_ru}</strong> · {m.analyzed_games}/{m.available_games} партий</summary><span>{m.n_choice_points} точек выбора</span>{m.description&&<small>{m.description}</small>}{axes.map(a=><div key={a.key}><small>{a.left} ↔ {a.right}: {m.dimensions[a.key]?.toFixed(1)??"—"} · n={m.axis_n[a.key]??0}</small></div>)}</details>)}</div>
  <button className="btn" onClick={refresh}>Обновить сравнение</button>
 </>
}
