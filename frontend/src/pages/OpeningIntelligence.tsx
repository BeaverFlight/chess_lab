import { useState } from 'react'
import { api, message, useData } from '../api/client'
import { askCoach, useCoachSources } from '../components/CoachDrawer'
import { Category, Empty, Header, Loading, Notice, go } from '../components/ui'
import type { Side } from '../types'
import Library from './Library'
import './opening-intelligence.css'

type Gap = {node_id:number; move_uci:string; move_san:string; fen:string; opening_family:string; label:string; missing:boolean; frequency_pct:number; conditional_frequency_pct:number; games:number; position_games:number; avg_eval_loss_after_exit_pawns:number|null; evaluated_games:number; score_pct:number|null; priority_score:number; priority:string; examples:{game_id:number;ply:number;san:string}[]}
type Variant = {name:string;games:number;score_pct:number|null;examples:number[]}
type Passport = {family:string;games:number;win_pct:number|null;draw_pct:number|null;loss_pct:number|null;score_pct:number|null;repertoire_coverage_pct:number;avg_exit_fullmove:number|null;opening_accuracy:number|null;middlegame_accuracy:number|null;opening_samples:number;middlegame_samples:number;exit_samples:number;variants:Variant[];structures:{name:string;games:number}[];problem_replies:Gap[];examples:number[]}
type Recommendation = {slug:string;family_ru:string;score:number;description_ru:string;explanation:string;structures_json:string[]}
type RecommendationResult={style:Recommendation[];development:Recommendation[];choice_points:number;weak_skills:number;note:string}
type Tabiya={slug:string;label:string;family_ru:string;passport:{pawn_structure:string}}
const pct=(n:number|null|undefined)=>n==null?'—':n.toFixed(1)+'%'
const num=(n:number|null|undefined)=>n==null?'—':n.toFixed(1)
const tabs=['Паспорта дебютов','Граф и редактор','Пробелы и приоритеты','Подбор по Chess DNA']

function Bar({value}:{value:number|null}) {
  return <div className="opening-bar" aria-label={pct(value)}><span style={{width:(value??0)+'%'}}/></div>
}
function Examples({ids}:{ids:number[]}) {
  return <div className="opening-links">{ids.map(id=><a href={'#game/'+id} key={id}>Партия №{id}</a>)}</div>
}
function GapExamples({gap}:{gap:Gap}) {
  return <div className="opening-links">{gap.examples.map(ex=><a href={'#game/'+ex.game_id+'/'+(ex.ply-1)} key={ex.game_id}>№{ex.game_id} · {ex.san}</a>)}</div>
}
function PassportCards({query}:{query:string}) {
  const {data,error}=useData<Passport[]>('/openings/passports?'+query)
  if(!data) return <Loading error={error}/>
  if(!data.length) return <Empty title="Нет партий для выбранной стороны">Проверьте имя игрока в настройках, импорт партий и фильтр контроля.</Empty>
  return <div className="opening-cards">{data.map(p=><section className="panel opening-card" key={p.family}>
    <div className="spread"><h2>{p.family}</h2><span className="muted">{p.games} партий</span></div>
    <div className="opening-metrics">
      <div><small>Победный счёт</small><strong>{pct(p.score_pct)}</strong><small>В / Н / П: {pct(p.win_pct)} / {pct(p.draw_pct)} / {pct(p.loss_pct)}</small></div>
      <div><small>Покрытие 6 полуходов</small><strong>{pct(p.repertoire_coverage_pct)}</strong><Bar value={p.repertoire_coverage_pct}/></div>
      <div><small>Точность дебюта</small><strong>{pct(p.opening_accuracy)}</strong><small>{p.opening_samples} оценённых ходов</small></div>
      <div><small>Точность миттельшпиля</small><strong>{pct(p.middlegame_accuracy)}</strong><small>{p.middlegame_samples} оценённых ходов</small></div>
      <div><small>Выход из теории</small><strong>{num(p.avg_exit_fullmove)}</strong><small>{p.exit_samples} партий с известным выходом</small></div>
    </div>
    <h3>Подварианты</h3>
    {p.variants.map(v=><details key={v.name} className="opening-variant"><summary><span>{v.name}</span><span>{v.games} партий · {pct(v.score_pct)}</span></summary><Bar value={v.score_pct}/><Examples ids={v.examples}/></details>)}
    <h3>Типовые структуры</h3>
    <p>{p.structures.length?p.structures.map(s=>s.name+' ('+s.games+')').join(' · '):'Нет данных о структурах'}</p>
    <h3>Проблемные ответы</h3>
    {p.problem_replies.length?p.problem_replies.map(g=><div key={g.node_id+g.move_uci}><strong>{g.move_san}</strong> · {g.games} партий · {num(g.avg_eval_loss_after_exit_pawns)} пешек<GapExamples gap={g}/></div>):<p className="muted">Проблемные ветки не обнаружены по имеющимся данным.</p>}
    <details><summary>Примеры партий</summary><Examples ids={p.examples}/></details>
  </section>)}</div>
}
function GapTable({query}:{query:string}) {
  const {data,error,refresh}=useData<Gap[]>('/openings/gaps?'+query)
  const [note,setNote]=useState(''),[busy,setBusy]=useState('')
  async function add(g:Gap) {
    setBusy(g.node_id+g.move_uci)
    try {
      const r=await api<{study_id?:number;existing:boolean}>('/openings/nodes/'+g.node_id+'/branches','POST',{move_uci:g.move_uci})
      setNote(r.existing?'Ветка уже в графе.':'Ответ добавлен в граф. Теперь добавьте собственное продолжение в редакторе.')
      refresh()
      if(r.study_id)go('line/'+r.study_id+'/1')
    } catch(e){setNote(message(e))} finally {setBusy('')}
  }
  if(!data)return <Loading error={error}/>
  return <section className="panel">
    <h2>Очередь подготовки</h2><p className="muted">Частота — доля выбранных партий; потери — ухудшение оценки за пять полных ходов после выхода из подготовки. Приоритет = частота × max(0,2; потери). Без оценки показан минимальный приоритет по частоте, а не выдуманная потеря.</p>
    <Notice text={note}/>
    {!data.length?<Empty title="Пробелы не обнаружены">Добавьте дебютные линии и импортируйте свои партии. Без графа границу подготовки определить нельзя.</Empty>:<div className="opening-table"><table><thead><tr><th>Ветка</th><th>Частота</th><th>Потери</th><th>Приоритет</th><th>Действия</th></tr></thead><tbody>
      {data.map(g=><tr key={g.node_id+g.move_uci}>
        <td><strong>{g.opening_family} · {g.move_san}</strong><small>{g.label} · {g.missing?'Нет в графе':'Слабый результат'}</small><GapExamples gap={g}/></td>
        <td>{pct(g.frequency_pct)}<small>{g.games} партий · в позиции {pct(g.conditional_frequency_pct)}</small></td>
        <td>{num(g.avg_eval_loss_after_exit_pawns)}<small>{g.evaluated_games} оценённых партий</small></td>
        <td><span className={'opening-priority '+(g.priority==='Высокий'?'high':g.priority==='Средний'?'medium':'low')}>{g.priority}</span><small>{g.priority_score.toFixed(1)} балла</small></td>
        <td><div className="opening-links"><button disabled={!g.missing||!!busy} onClick={()=>void add(g)}>В граф</button><button onClick={()=>askCoach({label:'Пробел: '+g.move_san,url:'/openings/context?'+query+'&node_id='+g.node_id+'&move_uci='+encodeURIComponent(g.move_uci),preset:'repertoire'})}>В ИИ</button></div></td>
      </tr>)}
    </tbody></table></div>}
  </section>
}
function Recommendations({side}:{side:Side}) {
  const {data,error}=useData<RecommendationResult>('/openings/recommendations?side='+side)
  const [note,setNote]=useState(''),[busy,setBusy]=useState(false)
  async function add(slug:string) {
    setBusy(true)
    try {
      const r=await api<{study_id:number;ply:number}>('/openings/catalog/'+slug+'?side='+side,'POST')
      go('line/'+r.study_id+'/'+r.ply)
    } catch(e){setNote(message(e))} finally{setBusy(false)}
  }
  if(!data)return <Loading error={error}/>
  return <><section className="panel"><p>{data.note}</p><small>Точек выбора: {data.choice_points} · Слабых навыков с достаточной выборкой: {data.weak_skills}</small></section><Notice text={note}/><div className="opening-recommendations">
    {([['Под твои сильные стороны и стиль',data.style],['Для развития слабых навыков',data.development]] as const).map(([title,items])=><section className="panel" key={title}><h2>{title}</h2>
      {!items.length?<Empty title="Недостаточно данных">Рассчитайте Chess DNA или обновите карту навыков по разобранным партиям.</Empty>:items.map(r=><article className="opening-recommendation" key={r.slug}>
        <div className="spread"><h3>{r.family_ru}</h3><strong>{r.score.toFixed(1)}</strong></div><p>{r.explanation}</p><small>Структуры: {r.structures_json.join(' · ')}</small><button disabled={busy} onClick={()=>void add(r.slug)}>Добавить в репертуар</button>
      </article>)}
    </section>)}
  </div></>
}
function Editor({side}:{side:Side}) {
  const {data,error}=useData<Tabiya[]>('/openings/tabiyas')
  const [note,setNote]=useState(''),[busy,setBusy]=useState(false)
  async function add(slug:string) {
    setBusy(true)
    try {const r=await api<{study_id:number;ply:number}>('/openings/tabiyas/'+slug+'?side='+side,'POST');go('line/'+r.study_id+'/'+r.ply)}
    catch(e){setNote(message(e))} finally{setBusy(false)}
  }
  return <><section className="panel"><h2>Табии и планы</h2><p>Откройте подготовленную главу, чтобы изучить паспорт структуры и потренировать планы на доске.</p><Notice text={note}/>
    {!data?<Loading error={error}/>:<div className="opening-tabiyas">{data.map(t=><article key={t.slug}><strong>{t.label}</strong><p>{t.passport.pawn_structure}</p><button disabled={busy} onClick={()=>void add(t.slug)}>Открыть в графе</button></article>)}</div>}
  </section><Library repertoire={true} selectedSide={side} key={side}/></>
}
export default function OpeningIntelligence() {
  const [tab,setTab]=useState(0),[side,setSide]=useState<Side>('white'),[category,setCategory]=useState('')
  const query=new URLSearchParams({side,category}).toString()
  useCoachSources([{label:'Дебютная лаборатория',url:'/openings/context?'+query,preset:'repertoire'}])
  return <div className="opening-lab">
    <Header title="Дебютная лаборатория" description="Изучайте не только порядок ходов, но и структуры, реальные результаты и планы."/>
    <div className="toolbar opening-tabs" role="tablist">{tabs.map((t,i)=><button role="tab" aria-selected={tab===i} key={t} className={tab===i?'primary':''} onClick={()=>setTab(i)}>{t}</button>)}</div>
    <div className="toolbar"><label>Репертуар <select value={side} onChange={e=>setSide(e.target.value as Side)}><option value="white">За белых</option><option value="black">За чёрных</option></select></label>{(tab===0||tab===2)&&<Category value={category} set={setCategory}/>}</div>
    {tab===0?<PassportCards query={query}/>:tab===1?<Editor side={side}/>:tab===2?<GapTable query={query}/>:<Recommendations side={side}/>}
  </div>
}
