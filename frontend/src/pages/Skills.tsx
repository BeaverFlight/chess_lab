import { useState } from 'react'
import { api, message, useData } from '../api/client'
import { ChessBoard } from '../components/ChessBoard'
import { Header } from '../components/ui'
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, Legend } from 'recharts'
import './skills.css'

type Breakdown = {score:number; n:number; raw:number}
type Cause = {skill_id:string; name_ru:string; score:number; confidence:string; n:number; reason_ru:string}
type Skill = {id:string; name_ru:string; description_ru:string; category:string; composite_score:number; total_opportunities:number; confidence:string; raw_success_rate:number|null; transfer_gap:number|null; interpretation_ru:string; breakdown:Record<string,Breakdown>; root_causes:Cause[]}
type Root = Skill & {children:Skill[]}
type Edge = {skill_id:string;depends_on_skill_id:string;reason_ru:string}
type Graph = {categories:Root[];dependencies:Edge[]}
type Evidence = {id:number;fen:string;source_type:string;source_ref:string;game_id:number|null;ply:number|null;occurred_at:string;severity:number}
type History = {snapshot_date:string;composite_score:number;game_score:number|null;training_score:number|null;opportunities:number}
type Detail = Skill & {history:History[];evidence:Record<string,Evidence[]>;dependencies:Edge[];related_skills:Record<string,string>}
const sourceNames:Record<string,string>={game:'Реальные партии',puzzle:'Тренировочные задачи',sparring:'Спарринг',cognitive:'Журнал расчёта',master_game:'Партии мастеров',repertoire:'Репертуар',exam:'Экзамены'}
const confidences:Record<string,string>={low:'Низкая',medium:'Средняя',high:'Высокая'}
const themes:Record<string,string>={'tactics.forks':'fork','tactics.pins':'pin','tactics.discovered':'discoveredAttack','tactics.intermezzo':'intermezzo','tactics.quiet_combo':'quietMove','tactics.mating_nets':'mate','endgame.pawn':'pawnEndgame','endgame.rook':'rookEndgame','calculation.depth':'long'}
function trainingLink(s:Skill){
  if(themes[s.id])return '#training/tactics/'+themes[s.id]
  if(s.id==='tactics.blunder_avoidance'||s.id==='strategy.prophylaxis')return '#training/attention'
  if(s.id==='strategy.positional_exchanges')return '#training/exchanges'
  if(s.category==='endgame')return '#training/endgames'
  if(s.category==='calculation')return '#training/vision'
  if(s.category==='opening')return '#daily'
  if(s.category==='practical')return '#training/arena'
  if(s.category==='strategy')return '#atlas'
  return '#training/tactics'
}
function Bar({score,n}:{score:number;n:number}){
  return <div className="skill-bar" role="progressbar" aria-valuenow={n?Math.round(score):undefined} aria-label={n?'Успешность':'Нет данных'}><span style={{width:n?score+'%':'0%'}}/></div>
}
function Score({s}:{s:Skill}){return <><span>{s.total_opportunities?Math.round(s.composite_score)+' / 100':'Нет данных'}</span><small>{confidences[s.confidence]} · n={s.total_opportunities}</small></>}
export default function Skills(){
  const graph=useData<Graph>('/skills/graph')
  const [selected,setSelected]=useState('tactics.forks')
  const detail=useData<Detail>('/skills/'+selected)
  const [busy,setBusy]=useState(false)
  const [notice,setNotice]=useState('')
  const [success,setSuccess]=useState('0')
  const [preview,setPreview]=useState<Evidence|null>(null)
  async function rebuild(){
    setBusy(true);setNotice('')
    try{const result=await api<{games:number;changed_games:number;opportunities:number}>('/skills/rebuild','POST')
      setNotice('Партий: '+result.games+' · обновлено: '+result.changed_games+' · возможностей: '+result.opportunities)
      graph.refresh();detail.refresh()
    }catch(e){setNotice(message(e))}finally{setBusy(false)}
  }
  function choose(id:string){setSelected(id);setPreview(null)}
  const d=detail.data
  return <>
    <Header title="Карта навыков" description="Успешность на обнаруженных возможностях, а не количество ошибок. Разделяем самостоятельную игру и тренировку."/>
    <div className="panel skill-toolbar"><button disabled={busy} onClick={()=>void rebuild()}>{busy?'Сбор доказательств…':'Пересчитать карту навыков'}</button><span role="status">{notice}</span><small>Для партий укажите своё шахматное имя в настройках. Используются сохранённые разборы, без запуска движка.</small></div>
    {graph.error&&<p role="alert">{graph.error}</p>}
    <div className="skill-layout">
      <div className="panel skill-list">
        {graph.data?.categories.map(root=><details key={root.id} open={root.category===selected.split('.')[0]||undefined}>
          <summary><b>{root.name_ru}</b> · {root.total_opportunities?Math.round(root.composite_score):'—'} / 100</summary>
          <button className="skill-row" onClick={()=>choose(root.id)}>Обзор категории <small>n={root.total_opportunities}</small></button>
          {root.children.map(s=><button key={s.id} className={'skill-row '+(selected===s.id?'skill-selected':'')} onClick={()=>choose(s.id)}>
            <span>{s.name_ru}</span><Score s={s}/><Bar score={s.composite_score} n={s.total_opportunities}/>{s.transfer_gap!==null&&s.transfer_gap>=20&&<small className="skill-warning">! Разрыв с партиями</small>}
          </button>)}
        </details>)}
      </div>
      <section className="panel skill-detail">
        {detail.error&&<p role="alert">{detail.error}</p>}
        {!d&&!detail.error&&<p>Загрузка навыка…</p>}
        {d&&<>
          <h2>{d.name_ru}</h2><p>{d.description_ru}</p><div className="skill-score"><Score s={d}/></div>
          <Bar score={d.composite_score} n={d.total_opportunities}/>
          <h3>Источники доказательств</h3>
          {Object.entries(sourceNames).map(([key,name])=>{const b=d.breakdown[key];return <div className="skill-source" key={key}><div><span>{name}</span><small>{b?Math.round(b.score)+' / 100 · n='+b.n+' · успехи '+Math.round(b.raw)+'%':'Нет данных'}</small></div><Bar score={b?.score??0} n={b?.n??0}/></div>})}
          <h3>Интерпретация</h3><p>{d.interpretation_ru}</p>
          {d.transfer_gap!==null&&<p className={d.transfer_gap>=20?'skill-warning':''}>Разрыв переноса: {d.transfer_gap.toFixed(1)} п. п.</p>}
          <h3>Граф зависимостей (первопричины)</h3>
          <p><small>Стрелки показывают предпосылки, не доказывают причинность.</small></p>
          <div className="skill-dependency">
            <div><b>Что влияет</b>{d.dependencies.filter(e=>e.skill_id===d.id).map(e=><button key={e.depends_on_skill_id} title={e.reason_ru} onClick={()=>choose(e.depends_on_skill_id)}>{d.related_skills[e.depends_on_skill_id]}</button>)}</div>
            <strong>→ {d.name_ru} →</strong>
            <div><b>На что влияет</b>{d.dependencies.filter(e=>e.depends_on_skill_id===d.id).map(e=><button key={e.skill_id} title={e.reason_ru} onClick={()=>choose(e.skill_id)}>{d.related_skills[e.skill_id]}</button>)}</div>
          </div>
          {d.root_causes.length?d.root_causes.map(c=><div className="skill-cause" key={c.skill_id}><button onClick={()=>choose(c.skill_id)}>{c.name_ru} · {Math.round(c.score)}/100 · n={c.n}</button><p>{c.reason_ru} ({confidences[c.confidence]} достоверность)</p></div>):<p>Слабые подтверждённые зависимости пока не обнаружены.</p>}
          <h3>Динамика</h3>
          {d.history.length?<div style={{height:210}}><ResponsiveContainer width="100%" height="100%"><LineChart data={d.history}><XAxis dataKey="snapshot_date"/><YAxis domain={[0,100]}/><Tooltip contentStyle={{background:'#20252e',color:'#fff'}}/><Legend/><Line dataKey="composite_score" name="Общий" stroke="#a78bfa"/><Line dataKey="game_score" name="Партии" stroke="#60a5fa"/><Line dataKey="training_score" name="Тренировка" stroke="#34d399"/></LineChart></ResponsiveContainer></div>:<p>История появится после пересчёта.</p>}
          <h3>Позиции-доказательства</h3>
          <div className="skill-tabs">{[['0','Промахи'],['1','Успехи']].map(([value,label])=><button key={value} aria-pressed={success===value} onClick={()=>{setSuccess(value);setPreview(null)}}>{label}</button>)}</div>
          <div className="skill-evidence">{(d.evidence[success]??[]).map(e=><div key={e.id} onMouseEnter={()=>setPreview(e)} onMouseLeave={()=>setPreview(null)}>
            <button onFocus={()=>setPreview(e)} onClick={()=>setPreview(e)}>{sourceNames[e.source_type]} · {e.occurred_at.slice(0,10)}{e.ply!==null?' · полуход '+e.ply:''}</button>
            {e.game_id!==null&&e.ply!==null?<a href={'#game/'+e.game_id+'/'+Math.max(0,e.ply-1)}>Открыть партию</a>:<a href={'#sandbox/'+encodeURIComponent(e.fen)}>Открыть позицию</a>}
            {e.source_ref.includes(':historical:')&&<small>Исторический агрегат; дата последнего обновления</small>}
          </div>)}</div>
          {!d.evidence[success]?.length&&<p>Нет позиций для этого результата.</p>}
          {preview&&<div className="skill-preview"><ChessBoard fen={preview.fen} side={preview.fen.split(' ')[1]==='b'?'black':'white'}/></div>}
          <a className="skill-train" href={trainingLink(d)}>Перейти к тренировке навыка</a>
        </>}
      </section>
    </div>
  </>
}
