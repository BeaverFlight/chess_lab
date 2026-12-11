import { useEffect, useRef, useState } from 'react'
import { Chess } from 'chess.js'
import { BarChart, Bar, LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, ReferenceLine } from 'recharts'
import { api, message, useData } from '../api/client'
import { ChessBoard } from '../components/ChessBoard'
import { askCoach } from '../components/CoachDrawer'
import { Header } from '../components/ui'
import './cognitive.css'

const tabs = [
  ['candidates','Генерация кандидатов'], ['calc_tree','Дерево расчёта'],
  ['intuition_vs_calc','Интуиция и расчёт'], ['eval_calibration','Оценка позиции'],
  ['analytics','Диагностика и калибровка'],
] as const
type Mode = typeof tabs[number][0]
type Task = {token:string;fen:string;source_type:string;source_ref:string;position_type:string;started_at:string;limit_sec:number}
type Candidate = {move:string;idea:string;at_sec:number}
type Branch = {moves:string[];evaluation:string}
type LineData = {pv:string[];san:string;cp:number;depth:number}
type Evidence = {code:string;path:string[];engine?:string;gap_cp?:number;actual?:string;subjective?:string;expected?:string[]}
type Result = {id:number;score:number;is_success:number;root_causes:string[];engine:{root:{top_lines:LineData[];cp:number};acceptable:string[];evidence:Evidence[];first_divergence:Evidence|null;losses?:Record<string,number>;strong_count?:number;pv1_found?:boolean;diversity?:number;threat_cp?:number|null;defense_covered?:boolean;candidate_times?:number[];timing_ok?:boolean;ideas?:string[];verdict?:string;intuition_loss?:number;final_loss?:number;actual?:string;subjective?:string;factor_differences?:Record<string,number>}}
type Bucket = {label:string;n:number;confidence:number|null;success:number|null}
type Calibration = {n:number;buckets:Bucket[];brier:number|null;ece:number|null}
type Report = {causes:Record<string,{count:number;examples:{id:number;fen:string;mode:Mode}[]}>;calibration:Calibration;by_type:Record<string,Calibration>;intuition:Record<string,number>}
const causes:Record<string,string> = {
  not_found_candidate:'Не найден сильный кандидат', visualization_error:'Ошибка визуализации',
  incomplete_calc:'Незавершённый расчёт', missed_opponent_reply:'Пропущен ответ соперника',
  eval_error:'Ошибка оценки листа', choice_error:'Ошибка выбора', insufficient_control:'Недостаточная проверка',
}
const levels:Record<string,string> = {winning:'Выиграно',better:'Лучше',equal:'Равно',worse:'Хуже',losing:'Проиграно'}
const factors:Record<string,string> = {activity:'Активность фигур',bishop_quality:'Качество слонов',knight_quality:'Качество коней',rook_quality:'Качество ладей',king_safety:'Безопасность короля',pawn_structure:'Пешечная структура',space:'Пространство',center_control:'Контроль центра',coordination:'Координация',development:'Развитие',material:'Материал',initiative:'Инициатива'}
const types:Record<string,string> = {general:'Общее',tactics:'Тактика',defense:'Защита',positional:'Позиционная игра',endgame:'Эндшпиль'}
const sources:Record<string,string> = {auto:'Автоматически',game:'Мои партии',master:'Партии мастеров',puzzle:'Задачи',custom:'Своя позиция'}
const verdicts:Record<string,string> = {both_good:'Оба решения хороши',both_bad:'Оба решения с ошибкой',improved_by_calc:'Расчёт помог',overthinking_hurt:'Расчёт помешал'}
const brushes=['green','blue','red','yellow']
function marks(moves:string[]){return moves.map((m,i)=>({orig:m.slice(0,2),dest:m.slice(2,4),brush:brushes[i%4]}))}
function play(fen:string,path:string[]){
  const game=new Chess(fen)
  for(const m of path)game.move({from:m.slice(0,2),to:m.slice(2,4),promotion:m[4]})
  return game
}
function san(fen:string,path:string[]){
  try { const game= new Chess(fen);return path.map(m=>game.move({from:m.slice(0,2),to:m.slice(2,4),promotion:m[4]}).san).join(' ') } catch{return path.join(' ')}
}
function Evaluation({value,onChange}:{value:string;onChange:(s:string)=>void}){
  return <div className="cog-options">{Object.entries(levels).map(([k,v])=><button key={k} className={value===k?'cog-selected':''} onClick={()=>onChange(k)}>{v}</button>)}</div>
}
function CalibrationView(){
  const report=useData<Report>('/cognitive/analytics')
  const [type,setType]=useState('all'),[example,setExample]=useState<string>()
  if(!report.data)return <div className="panel">{report.error||'Загрузка журнала…'}</div>
  const d=report.data,c=type==='all'?d.calibration:d.by_type[type]
  const curve=c.buckets.filter(b=>b.n>0).map(b=>({...b,confidence:b.confidence??0}))
  const bar=Object.entries(d.causes).map(([key,v])=>({name:causes[key],count:v.count,key}))
  return <div className="cog-analytics">
    <div className="panel"><h2>Причины ошибок мышления</h2><p>Число обнаруженных признаков; одна сессия может иметь несколько причин.</p>
      <ResponsiveContainer width="100%" height={300}><BarChart data={bar} layout="vertical" margin={{left:12,right:20}}><CartesianGrid stroke="#334155" strokeDasharray="3 3"/><XAxis type="number" allowDecimals={false}/><YAxis type="category" dataKey="name" width={180} tick={{fontSize:11}}/><Tooltip/><Bar dataKey="count" name="Сессии" fill="#60a5fa"/></BarChart></ResponsiveContainer>
      {Object.entries(d.causes).map(([k,v])=><details key={k}><summary>{causes[k]} · {v.count}</summary>{v.examples.map(e=><button key={e.id} onClick={()=>setExample(e.fen)}>Сессия №{e.id} · {tabs.find(t=>t[0]===e.mode)?.[1]}</button>)}</details>)}
      {example&&<div className="cog-example"><ChessBoard fen={example} side={example.split(' ')[1]==='w'?'white':'black'}/><button onClick={()=>setExample(undefined)}>Закрыть пример</button></div>}
    </div>
    <div className="panel"><h2>Уверенность vs фактическая успешность</h2>
      <label>Тип позиции <select value={type} onChange={e=>setType(e.target.value)}><option value="all">Все</option>{Object.entries(types).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
      <div className="cog-stats"><span>Сессий <b>{c.n}</b></span><span>Brier Score <b>{c.brier?.toFixed(3)??'—'}</b></span><span>ECE <b>{c.ece===null?'—':(100*c.ece).toFixed(1)+'%'}</b></span></div>
      <ResponsiveContainer width="100%" height={280}><LineChart data={curve}><CartesianGrid stroke="#334155" strokeDasharray="3 3"/><XAxis type="number" domain={[0,100]} dataKey="confidence" unit="%"/><YAxis domain={[0,100]} unit="%"/><Tooltip/><ReferenceLine segment={[{x:0,y:0},{x:100,y:100}]} stroke="#94a3b8" strokeDasharray="5 5"/><Line dataKey="success" name="Успешность" stroke="#34d399" strokeWidth={2} dot/></LineChart></ResponsiveContainer>
      <table><thead><tr><th>Интервал</th><th>n</th><th>Уверенность</th><th>Успех</th></tr></thead><tbody>{c.buckets.map(b=><tr key={b.label}><td>{b.label}</td><td>{b.n}</td><td>{b.confidence?.toFixed(1)??'—'}</td><td>{b.success?.toFixed(1)??'—'}</td></tr>)}</tbody></table>
      <p>Ниже Brier Score и ECE — лучше. Малые выборки нестабильны. Метрики характеризуют выполнение шахматных заданий, а не личность.</p>
    </div>
    <div className="panel"><h2>Интуиция и расчёт</h2>{Object.entries(d.intuition).map(([k,v])=><p key={k}>{verdicts[k]}: <b>{v}</b></p>)}<button onClick={()=>askCoach({label:'Журнал мышления',url:'/coach/context/cognitive',preset:'training'})}>Обсудить журнал мышления с ИИ</button></div>
  </div>
}
function Review({task,result,branches}:{task:Task;result:Result;branches:Branch[]}){
  const e=result.engine
  const [preview,setPreview]=useState<string[]>([])
  const side=task.fen.split(' ')[1]==='w'?'white':'black'
  return <div className="panel cog-review"><h2>Разбор · {result.score.toFixed(0)} / 100</h2><b>{result.is_success?'Задание выполнено':'Есть материал для тренировки'}</b>
    {e.verdict&&<p>{verdicts[e.verdict]} · потери: {e.intuition_loss} → {e.final_loss} сп</p>}
    {e.actual&&<p>Ваша оценка: {levels[e.subjective||'']} · Движок: {levels[e.actual]}</p>}
    {e.factor_differences&&<details><summary>Позиционные признаки (эвристика, белые минус чёрные)</summary>{Object.entries(e.factor_differences).map(([k,v])=><p key={k}>{factors[k]}: {v.toFixed(1)}</p>)}</details>}
    {e.strong_count!==undefined&&<p>Сильных кандидатов: {e.strong_count} · Первый ход движка: {e.pv1_found?'найден':'не найден'} · Разных типов фигур: {e.diversity} · Защита: {e.defense_covered?'учтена / не требовалась':'не учтена'} · Угроза: {e.threat_cp??'—'} сп</p>}
    {e.candidate_times&&<p>Время появления кандидатов: {e.candidate_times.map(t=>t.toFixed(1)+' с').join(' · ')} · {e.timing_ok?'Темп выдержан':'Первый кандидат найден поздно или нарушен лимит'}</p>}
    {e.losses&&Object.entries(e.losses).map(([m,l])=><p key={m}>{san(task.fen,[m])}: потеря {l} сп {l<=35?'· равноценный ход':''}</p>)}
    <div className="cog-review-grid"><div><ChessBoard fen={task.fen} side={side} marks={marks(preview)} numbered/><small>Стрелки показывают линию, фигуры остаются на исходных местах.</small></div><div>
      <h3>Продолжения Stockfish</h3><p>Равноценные ответы (до 35 сп): {e.acceptable.map(m=>san(task.fen,[m])).join(', ')}</p>{e.root.top_lines.map((l,i)=><button className="cog-line" key={i} onClick={()=>setPreview(l.pv.slice(0,4))}>{l.san||san(task.fen,l.pv)} · {l.cp} сп (за белых) · глубина {l.depth}</button>)}
      {branches.length>0&&<><h3>Ваше дерево</h3>{branches.map((b,i)=><button className="cog-line" key={i} onClick={()=>setPreview(b.moves)}>{san(task.fen,b.moves)} · {levels[b.evaluation]}</button>)}</>}
      {e.first_divergence&&<p className="cog-warning">Первое расхождение: {san(task.fen,e.first_divergence.path)||'корень'} · {e.first_divergence.gap_cp} сп <button onClick={()=>setPreview([...e.first_divergence!.path,...(e.first_divergence!.engine?[e.first_divergence!.engine]:[])])}>Показать</button></p>}
      <h3>Диагностика</h3>{result.root_causes.length===0?<p>Явных признаков ошибок не обнаружено.</p>:result.root_causes.map(c=><p key={c}>{causes[c]}</p>)}
      {e.evidence.map((v,i)=><button className="cog-line" key={i} onClick={()=>setPreview([...v.path,...(v.engine?[v.engine]:[])])}>{causes[v.code]} · {san(task.fen,v.path)||'корень'} {v.gap_cp!==undefined?'· '+v.gap_cp+' сп':''} {v.actual?'· '+levels[v.actual]:''}</button>)}
    </div></div>
    <small>Причины — признаки, обнаруженные по заданию и расчётам движка; не оценка личности.</small>
  </div>
}
export default function Cognitive(){
  const [mode,setMode]=useState<Mode>('candidates'),[source,setSource]=useState('auto'),[custom,setCustom]=useState('')
  const [task,setTask]=useState<Task>(),[busy,setBusy]=useState(false),[error,setError]=useState('')
  const [confidence,setConfidence]=useState(50),[deadline,setDeadline]=useState(0),[remaining,setRemaining]=useState(0)
  const [candidates,setCandidates]=useState<Candidate[]>([]),[branches,setBranches]=useState<Branch[]>([{moves:[],evaluation:''}]),[active,setActive]=useState(0)
  const [finalMove,setFinalMove]=useState(''),[firstMove,setFirstMove]=useState(''),[phase,setPhase]=useState(1)
  const [illegal,setIllegal]=useState(0),[evaluation,setEvaluation]=useState(''),[selectedFactors,setFactors]=useState<string[]>([])
  const [result,setResult]=useState<Result>(),[promotion,setPromotion]=useState('')
  const started=useRef(0)
  useEffect(()=>{if(!deadline)return;const tick=()=>setRemaining(Math.max(0,Math.ceil((deadline-Date.now())/1000)));tick();const id=window.setInterval(tick,200);return()=>window.clearInterval(id)},[deadline])
  function reset(){setTask(undefined);setResult(undefined);setError('');setDeadline(0);setRemaining(0);setConfidence(50);setCandidates([]);setBranches([{moves:[],evaluation:''}]);setActive(0);setFinalMove('');setFirstMove('');setPhase(1);setIllegal(0);setEvaluation('');setFactors([]);setPromotion('')}
  async function start(){
    reset();setBusy(true)
    try{const t=await api<Task>('/cognitive/next?mode='+mode+'&source='+source+(source==='custom'?'&fen='+encodeURIComponent(custom):''));setTask(t);started.current=Date.now();setRemaining(t.limit_sec);setDeadline(Date.now()+1000*t.limit_sec)}
    catch(e){setError(message(e))}finally{setBusy(false)}
  }
  const current=branches[active]?.moves||[]
  const enabled=!!task&&!result&&!busy&&remaining>0
  function chooseMove(m:string){
    if(!task||!enabled)return
    try{play(task.fen,mode==='calc_tree'?[...current,m]:[m])}catch{if(mode==='calc_tree'&&current.length>=1)setIllegal(n=>n+1);setError('Нелегальный ход в выбранной ветке');return}
    setError('')
    if(mode==='candidates'){if(!candidates.some(c=>c.move===m)&&candidates.length<4)setCandidates(v=>[...v,{move:m,idea:'',at_sec:(Date.now()-started.current)/1000}])}
    else if(mode==='calc_tree'){if(current.length<4)setBranches(v=>v.map((b,i)=>i===active?{moves:[...b.moves,m],evaluation:''}:b))}
    else if(mode==='intuition_vs_calc'){if(phase===1)setFirstMove(m);else setFinalMove(m)}
  }
  function arrow(from:string,to:string){
    if(!task||!enabled||mode==='eval_calibration')return
    const game=play(task.fen,mode==='calc_tree'?current:[])
    const options=game.moves({verbose:true}).filter(m=>m.from===from&&m.to===to)
    if(options.some(m=>m.promotion)){setPromotion(from+to);return}
    chooseMove(from+to)
  }
  async function lockIntuition(){
    if(!task||!firstMove||busy)return
    setBusy(true);setError('')
    try{await api('/cognitive/intuition','POST',{token:task.token,move:firstMove,confidence_pct:confidence});setPhase(2);setConfidence(50);setFinalMove('');setRemaining(90);setDeadline(Date.now()+90000)}
    catch(e){setError(message(e))}finally{setBusy(false)}
  }
  const roots=Array.from(new Set(branches.filter(b=>b.moves.length).map(b=>b.moves[0])))
  const distinctLeaves=branches.every((b,i)=>!branches.some((other,j)=>i!==j&&b.moves.length<=other.moves.length&&b.moves.every((m,k)=>m===other.moves[k])))
  const ready=mode==='candidates'?candidates.length>=2:mode==='calc_tree'?distinctLeaves&&branches[0].moves.length>=2&&branches.every(b=>b.moves.length&&b.evaluation)&&!!finalMove&&roots.includes(finalMove):mode==='intuition_vs_calc'?phase===2&&!!finalMove:!!evaluation&&selectedFactors.length>0
  async function finish(){
    if(!task||!ready||busy)return
    setBusy(true);setError('')
    try{const v=await api<Result>('/cognitive/finish','POST',{token:task.token,confidence_pct:confidence,payload:{candidates,branches:mode==='calc_tree'?branches:[],final_move:finalMove||null,illegal_attempts:illegal,evaluation:evaluation||null,factors:selectedFactors}});setResult(v);setDeadline(0)}
    catch(e){setError(message(e))}finally{setBusy(false)}
  }
  const timedOut=!!task&&!result&&deadline>0&&remaining===0
  const hasAutoLocked=useRef(''),hasAutoFinished=useRef('')
  useEffect(()=>{if(timedOut&&mode==='intuition_vs_calc'&&phase===1&&firstMove&&task&&hasAutoLocked.current!==task.token){hasAutoLocked.current=task.token;void lockIntuition()}},[timedOut,mode,phase,firstMove,task])
  useEffect(()=>{if(timedOut&&ready&&task&&!busy&&hasAutoFinished.current!==task.token){hasAutoFinished.current=task.token;void finish()}},[timedOut,ready,task,busy])
  const arrows=mode==='candidates'?candidates.map(c=>c.move):mode==='calc_tree'?current:mode==='intuition_vs_calc'?(phase===1?[firstMove]:[finalMove]).filter(Boolean):[]
  return <>
    <Header title="Лаборатория мышления" description="Восприятие → кандидаты → расчёт → оценка → выбор → контроль. Тренируем процесс, а не только правильный ход."/>
    <div className="cog-tabs">{tabs.map(([k,v])=><button key={k} disabled={busy} className={k===mode?'cog-selected':''} onClick={()=>{reset();setMode(k)}}>{v}</button>)}</div>
    {mode==='analytics'?<CalibrationView/>:<>
      <div className="panel cog-toolbar"><label>Источник <select disabled={busy} value={source} onChange={e=>setSource(e.target.value)}>{Object.entries(sources).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select></label>{source==='custom'&&<input placeholder="FEN позиции" value={custom} onChange={e=>setCustom(e.target.value)}/>}<button disabled={busy} onClick={()=>void start()}>{busy?'Движок работает…':task?'Следующая позиция':'Начать тренировку'}</button>{task&&!result&&<b className={remaining<=10?'cog-warning':''}>{remaining} с</b>}</div>
      {error&&<p className="cog-warning" role="alert">{error}</p>}
      {task&&!result&&<div className="cog-workspace"><div className="panel"><p>{sources[task.source_type]} · {types[task.position_type]} · Ход {task.fen.split(' ')[1]==='w'?'белых':'чёрных'}</p>
        <ChessBoard key={task.token} fen={task.fen} side={task.fen.split(' ')[1]==='w'?'white':'black'} onArrow={arrow} marks={marks(arrows)} numbered/>
        {promotion&&<div>{Object.entries({q:'Ферзь',r:'Ладья',b:'Слон',n:'Конь'}).map(([k,v])=><button key={k} onClick={()=>{chooseMove(promotion+k);setPromotion('')}}>{v}</button>)}</div>}
        <p>Выберите начальную и конечную клетки. Фигуры остаются на месте; стрелки показывают ваш расчёт.</p>
      </div><div className="panel">
        {mode==='candidates'&&<><h2>Найдите 2–4 кандидата</h2><p>Рассмотрите разные планы, включая ответ на угрозу соперника.</p>{candidates.map((c,i)=><div className="cog-row" key={c.move}><b>{i+1}. {san(task.fen,[c.move])}</b><select disabled={!enabled} value={c.idea} onChange={e=>setCandidates(v=>v.map((x,j)=>i===j?{...x,idea:e.target.value}:x))}><option value="">Без метки</option>{['атака','позиция','защита'].map(x=><option key={x}>{x}</option>)}</select><button disabled={!enabled} onClick={()=>setCandidates(v=>v.filter((_,j)=>j!==i))}>Удалить</button></div>)}</>}
        {mode==='calc_tree'&&<><h2>Расчёт дерева без передвижения фигур</h2><p>Главная ветка — 2–4 полухода. Для ответа соперника создайте развилку от нужного узла. Оцените каждый лист с точки зрения вашей стороны.</p><div className="cog-options">{branches.map((b,i)=><button key={i} className={i===active?'cog-selected':''} onClick={()=>setActive(i)}>{i===0?'Главная':'Ветка '+(i+1)} · {b.moves.length}</button>)}</div>
          <div className="cog-tree">{current.map((m,i)=><div key={i} style={{marginLeft:i*14}}>{i+1}. {san(task.fen,current.slice(0,i+1)).split(' ').at(-1)} <button disabled={!enabled||branches.length>=8||i>=current.length-1} onClick={()=>{setBranches(v=>[...v,{moves:current.slice(0,i+1),evaluation:''}]);setActive(branches.length)}}>Развилка</button></div>)}</div>
          <div className="cog-options"><button disabled={!enabled||!current.length} onClick={()=>setBranches(v=>v.map((b,i)=>i===active?{moves:b.moves.slice(0,-1),evaluation:''}:b))}>Убрать последний ход</button><button disabled={!enabled||branches.length>=8} onClick={()=>{setBranches(v=>[...v,{moves:[],evaluation:''}]);setActive(branches.length)}}>Другой кандидат</button>{active>0&&<button disabled={!enabled} onClick={()=>{setBranches(v=>v.filter((_,i)=>i!==active));setActive(0)}}>Удалить ветку</button>}</div>
          {!distinctLeaves&&branches.every(b=>b.moves.length>0)&&<p className="cog-warning">Ветки совпадают или заканчиваются во внутреннем узле. Продлите или удалите лишнюю ветку.</p>}<p>Нелегальных попыток после первого полухода: {illegal}</p><fieldset disabled={!enabled}><legend>Оценка выбранного листа</legend><Evaluation value={branches[active].evaluation} onChange={v=>setBranches(b=>b.map((x,i)=>i===active?{...x,evaluation:v}:x))}/></fieldset><label>Итоговый ход <select value={finalMove} disabled={!enabled} onChange={e=>setFinalMove(e.target.value)}><option value="">Выберите ход</option>{roots.map(m=><option key={m} value={m}>{san(task.fen,[m])}</option>)}</select></label>
        </>}
        {mode==='intuition_vs_calc'&&<><h2>{phase===1?'1. Первое впечатление':'2. Обдуманное решение'}</h2><p>{phase===1?'Выберите ход за 7 секунд.':'Первый ход зафиксирован. Теперь проверьте варианты и угрозы.'}</p><b>{(phase===1?firstMove:finalMove)?san(task.fen,[phase===1?firstMove:finalMove]):'Ход не выбран'}</b></>}
        {mode==='eval_calibration'&&<><h2>Оцените позицию за свою сторону</h2><fieldset disabled={!enabled}><Evaluation value={evaluation} onChange={setEvaluation}/><p>Какие 1–2 фактора определяют оценку?</p><div className="cog-options">{Object.entries(factors).map(([k,v])=><button key={k} className={selectedFactors.includes(k)?'cog-selected':''} disabled={!selectedFactors.includes(k)&&selectedFactors.length>=2} onClick={()=>setFactors(x=>x.includes(k)?x.filter(i=>i!==k):[...x,k])}>{v}</button>)}</div></fieldset></>}
        <label className="cog-confidence">Уверенность в успешности: <b>{confidence}%</b><input type="range" min={0} max={100} value={confidence} disabled={!enabled} onChange={e=>setConfidence(+e.target.value)}/></label>
        {timedOut&&<p className="cog-warning">Время вышло. Если ответ полный, он отправляется на проверку; иначе начните новую позицию.</p>}
        {mode==='intuition_vs_calc'&&phase===1?<button disabled={!firstMove||busy} onClick={()=>void lockIntuition()}>Зафиксировать интуицию</button>:<button disabled={!ready||busy} onClick={()=>void finish()}>Завершить и разобрать</button>}
      </div></div>}
      {task&&result&&<Review task={task} result={result} branches={mode==='calc_tree'?branches:[]}/>}
    </>}
  </>
}
