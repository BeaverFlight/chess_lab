import { useState } from 'react'
import { api, message, useData } from '../api/client'
import { ChessBoard } from './ChessBoard'
import { Notice, Loading, go } from './ui'
import type { Side } from '../types'
import '../pages/opening-intelligence.css'

type Passport = {pawn_structure:string;white_plans:string[];black_plans:string[];typical_breaks:string[];good_exchanges:string[];bad_exchanges:string[];key_squares:string[];dangers:string[];sample_master_slugs:string[]}
type Edge = {id:number;move_uci:string;move_san:string;quality:string;comment:string;stop_rule:string}
type NodeInfo = {id:number;label:string;opening_family:string;passport:Partial<Passport>;transposition_parents:Edge[];paths:string[][];paths_truncated:boolean;edges:Edge[];due:string|null}
type Drill={id:number;fen:string;side:Side;question:string;options:string[];move_question:string;sparring_id:number}
type Result={correct_plan:boolean;correct_move:boolean;correct:string;moves:string[];explanation:string;sparring_id:number}
const groups:[keyof Omit<Passport,'pawn_structure'|'sample_master_slugs'>,string][]=[
 ['white_plans','Планы белых'],['black_plans','Планы чёрных'],['typical_breaks','Пешечные прорывы'],['good_exchanges','Хорошие размены'],['bad_exchanges','Нежелательные размены'],['key_squares','Ключевые поля'],['dangers','Опасности']
]
function EdgeEditor({edge,refresh}:{edge:Edge;refresh:()=>void}) {
  const [quality,setQuality]=useState(edge.quality),[comment,setComment]=useState(edge.comment),[stop,setStop]=useState(edge.stop_rule),[note,setNote]=useState(''),[busy,setBusy]=useState(false)
  async function save(remove=false) {
    if(remove&&!window.confirm('Удалить эту ветку из всех глав, включая её продолжения?'))return
    setBusy(true)
    try {
      if(remove)await api('/openings/edges/'+edge.id+'/delete','POST')
      else await api('/openings/edges/'+edge.id,'PATCH',{quality,comment,stop_rule:stop})
      setNote('Сохранено в графе и PGN.')
      refresh()
      window.dispatchEvent(new Event('coach-applied'))
    }catch(e){setNote(message(e))}finally{setBusy(false)}
  }
  return <details className="opening-edge"><summary>{edge.move_san} · {({'main':'Основная','sideline':'Побочная','trap':'Ловушка','bad':'Плохой ход'} as Record<string,string>)[edge.quality]||edge.quality}</summary>
    <div className="form"><label>Качество<select value={quality} onChange={e=>setQuality(e.target.value)}><option value="main">Основная</option><option value="sideline">Побочная</option><option value="trap">Ловушка</option><option value="bad">Плохой ход</option></select></label><label>Общая заметка<textarea value={comment} onChange={e=>setComment(e.target.value)}/></label><label>Стоп-правило<textarea value={stop} onChange={e=>setStop(e.target.value)}/></label>
    <div className="opening-links"><button disabled={busy} onClick={()=>void save()}>Сохранить</button><button disabled={busy} onClick={()=>void save(true)}>Удалить ветку</button></div><Notice text={note}/></div>
  </details>
}
function PlanTraining({node}:{node:NodeInfo}) {
  const [drill,setDrill]=useState<Drill>(),[plan,setPlan]=useState(''),[move,setMove]=useState(''),[result,setResult]=useState<Result>(),[note,setNote]=useState(''),[busy,setBusy]=useState(false)
  async function start() {
    setBusy(true)
    try {setDrill(await api<Drill>('/openings/nodes/'+node.id+'/generate-plan-drills','POST'));setPlan('');setMove('');setResult(undefined);setNote('')}
    catch(e){setNote(message(e))}finally{setBusy(false)}
  }
  async function finish() {
    if(!drill)return
    setBusy(true)
    try {setResult(await api<Result>('/openings/plan-sessions/'+drill.id+'/finish','POST',{plan,move_uci:move}));setNote('')}
    catch(e){setNote(message(e))}finally{setBusy(false)}
  }
  return <div className="opening-training">
    <button className="primary" disabled={busy} onClick={()=>void start()}>{drill?'Новая тренировка':'Тренировать планы этой позиции'}</button>
    <Notice text={note}/>
    {drill&&<div className="form">
      <h3>{drill.question} ({drill.side==='white'?'за белых':'за чёрных'})</h3>
      {drill.options.map(o=><label key={o}><input type="radio" name={'opening-plan-'+drill.id} value={o} checked={plan===o} disabled={!!result} onChange={()=>setPlan(o)}/>{o}</label>)}
      <h3>{drill.move_question}</h3>
      <ChessBoard fen={drill.fen} side={drill.side} onMove={result?undefined:setMove} hint={result?.moves[0]} last={move}/>
      <p>Выбранный ход: {move||'сделайте ход на доске'}</p>
      {!result?<button disabled={busy||!plan||!move} onClick={()=>void finish()}>Проверить решения</button>:<><p>План: {result.correct_plan?'верно':'требует уточнения'} · Ход: {result.correct_move?'верно':'требует уточнения'}</p><strong>{result.correct}</strong><p>{result.explanation}</p><button onClick={()=>go('sparring/'+result.sparring_id)}>Разыграть табию против движка</button></>}
    </div>}
  </div>
}
export function OpeningNodePanel({fen,side}:{fen:string;side:Side}) {
  const {data,error,refresh}=useData<NodeInfo|null>('/openings/node?'+new URLSearchParams({fen,side}))
  if(data===undefined)return <Loading error={error}/>
  if(!data)return <section className="panel"><small>Позиция ещё не сохранена в графе. Сохраните главу, чтобы синхронизировать.</small><button onClick={refresh}>Обновить</button></section>
  return <section className="panel opening-node">
    <div className="spread"><h2>{data.label||'Узел дебютного графа'}</h2><button onClick={refresh}>Обновить</button></div>
    <p className="muted">{data.opening_family} · FSRS: {data.due?new Date(data.due).toLocaleDateString('ru-RU'):'нет истории повторения'}</p>
    {data.paths.length>1&&<details open><summary>⇄ {data.paths.length}{data.paths_truncated?'+':''} транспозиций · {data.transposition_parents.length} входящих рёбер</summary><ol>{data.paths.map((p,i)=><li key={i}>{p.join(' ')||'Начальная позиция'}</li>)}</ol></details>}
    <h3>Общие продолжения и стоп-правила</h3>
    {data.edges.length?data.edges.map(e=><EdgeEditor edge={e} refresh={refresh} key={e.id+e.comment+e.stop_rule+e.quality}/>):<small>Конец подготовленной ветки.</small>}
    {data.passport.pawn_structure&&<details className="opening-passport"><summary>Паспорт типового миттельшпиля</summary><p>{data.passport.pawn_structure}</p>
      {groups.map(([key,label])=><div key={key}><h3>{label}</h3><ul>{data.passport[key]?.map(v=><li key={v}>{v}</li>)}</ul></div>)}
      {!!data.passport.sample_master_slugs?.length&&<div><h3>Партии мастеров</h3><p>Примеры семейства и структур из библиотеки: {data.passport.sample_master_slugs.join(', ')}</p><a href="#master-games">Открыть библиотеку мастеров</a></div>}
      <PlanTraining node={data} key={data.id}/>
    </details>}
  </section>
}
