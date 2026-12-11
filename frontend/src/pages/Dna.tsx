import {useState} from 'react'
import '../components/dna.css'
import {Bar,BarChart,CartesianGrid,Legend,Line,LineChart,ResponsiveContainer,Tooltip,XAxis,YAxis} from 'recharts'
import {api,message,useData} from '../api/client'
import {Category,Header,Loading,Notice} from '../components/ui'

type Score=number|null
type Axis={key:string;left:string;right:string}
const axes:Axis[]=[
  {key:'tactical_vs_positional',left:'Позиционность',right:'Тактика'},
  {key:'risk_vs_cautious',left:'Осторожность',right:'Риск'},
  {key:'initiative_vs_reactive',left:'Реактивность / профилактика',right:'Инициатива'},
  {key:'open_vs_closed',left:'Закрытые позиции',right:'Открытые позиции'},
  {key:'complicating_vs_simplifying',left:'Упрощение',right:'Усложнение'},
  {key:'attack_vs_defense',left:'Защита',right:'Атака'},
  {key:'dynamic_vs_static',left:'Статика',right:'Динамика'},
  {key:'initiative_vs_material',left:'Материал',right:'Инициатива'},
  {key:'flank_vs_central',left:'Центр',right:'Фланг'},
  {key:'maneuver_vs_direct',left:'Прямолинейность',right:'Маневрирование'},
]
const metricLabels:Record<string,[string,string]>={
 created_critical_rate:['Создание критических позиций','Доля новых критических развилок после своего хода.'],
 opponent_error_rate_norm:['Ошибки соперника под давлением','Зевки после созданной сложной позиции.'],
 initiative_retention:['Удержание инициативы','Сохранение преимущества по активным угрозам после ответа соперника.'],
 forced_response_rate:['Вынужденные ответы','Доля ситуаций давления с одним приемлемым ответом.'],
 defensive_resistance:['Сопротивление','Объективная точность в позициях от −450 до −150 сп.'],
 comeback_rate:['Возвращение в игру','Возврат с Win% ≤ 20 до ≥ 45.'],
 conversion_reliability:['Надёжность реализации','Победа после достижения Win% ≥ 80 без падения ниже 65.'],
}
interface Slice{period_key:string;n_games:number;n_choice_points:number;dimensions:Record<string,Score>;confidence:string}
interface Pair{label_ru:string;preference_score:Score;effectiveness_score:Score;n_samples:number;n_opportunities:number;insight_ru:string}
interface Master{master_name:string;label_ru:string;n_games:number;n_choice_points:number;similarity:number;description:string;confidence:string}
interface Profile extends Slice{selected_games:number;processed_games:number;preference_vs_eff:Record<string,Pair>;master_similarity:Master[];master_baseline_count:number;disclaimer_ru:string;note_ru:string;needs_username:boolean;evolution:Slice[]}
interface Practical{n_games:number;selected_games:number;metrics:Record<string,Score>;sample_sizes:Record<string,number>;complexity_index:Score;complexity_n:number;resistance_profile:{range:string;n:number;accuracy:Score}[];examples:{game_id:number;ply:number;fen:string;san:string;gap:number;complexity:Score;opponent_error:boolean}[];normalization_note:string;needs_username:boolean}
const fmt=(n:Score|undefined)=>n==null?'—':n.toFixed(1)
const conf=(n:string)=>(({low:'Низкая',medium:'Средняя',high:'Высокая'} as Record<string,string>)[n]??n)
const tooltip={background:'#171c28',border:'1px solid #394151',color:'#e6e9f0'}
function Scale({axis,value,n}:{axis:Axis;value:Score;n:number}){
 return <div className="dna-axis">
  <div className="dna-axis-label"><span>{axis.left}</span><strong>{fmt(value)}</strong><span>{axis.right}</span></div>
  <div className="dna-track"><div className="dna-mid"/>{value!=null&&<div className="dna-fill" style={{left:Math.min(50,value)+'%',width:Math.abs(value-50)+'%'}}/>}{value!=null&&<div className="dna-marker" style={{left:value+'%'}}/>}</div>
  <div className="dna-axis-label muted"><small>0</small><small>n = {n} · 50 — баланс</small><small>100</small></div>
 </div>
}

export default function Dna(){
 const [tab,setTab]=useState<'style'|'evolution'|'practical'>('style')
 const [category,setCategory]=useState(''),[side,setSide]=useState(''),[rated,setRated]=useState(true),[last,setLast]=useState(''),[window,setWindow]=useState('month')
 const [note,setNote]=useState(''),[busy,setBusy]=useState(false)
 const q=new URLSearchParams({category,side,rated_only:String(rated)})
 if(last)q.set('last_n',last)
 const style=useData<Profile>('/dna/profile?'+q.toString()+'&window='+window)
 const practical=useData<Practical>('/practical/profile?'+q.toString())
 const p=style.data, r=practical.data
 async function recompute(){
   setBusy(true);setNote('Пересчёт новых и изменённых партий по сохранённым оценкам…')
   try{const d=await api<{recomputed:number;skipped:number;n_choice_points:number}>('/dna/recompute','POST');setNote('Обновлено партий: '+d.recomputed+' · Без изменений: '+d.skipped+' · Точек выбора в основной выборке: '+d.n_choice_points);style.refresh();practical.refresh()}
   catch(e){setNote(message(e))}finally{setBusy(false)}
 }
 async function refine(){
   setBusy(true)
   try{const d=await api<{queued:number}>('/practical/refine','POST',{limit:25});setNote('Поставлено уточнений MultiPV=5: '+d.queued+'. После завершения очереди нажмите «Пересчитать».')}
   catch(e){setNote(message(e))}finally{setBusy(false)}
 }
 const extreme=p?axes.filter(a=>p.dimensions[a.key]!=null).sort((a,b)=>Math.abs((p.dimensions[b.key]??50)-50)-Math.abs((p.dimensions[a.key]??50)-50)).slice(0,3):[]
 const trajectory=p?.evolution.map(e=>({period:e.period_key,n:e.n_choice_points,attack:e.dimensions.attack_vs_defense,positional:e.dimensions.tactical_vs_positional==null?null:100-e.dimensions.tactical_vs_positional,prophylaxis:e.dimensions.initiative_vs_reactive==null?null:100-e.dimensions.initiative_vs_reactive,simplify:e.dimensions.complicating_vs_simplifying==null?null:100-e.dimensions.complicating_vs_simplifying}))??[]
 return <>
  <Header title="Chess DNA и Практика" description="Характер решений, эволюция стиля и практические трудности для соперника." action={<button className="btn primary" disabled={busy} onClick={recompute}>{busy?'Выполняется…':'Пересчитать'}</button>}/>
  <section className="panel dna-filter">
   <Category value={category} set={setCategory}/>
   <select aria-label="Цвет" value={side} onChange={e=>setSide(e.target.value)}><option value="">Оба цвета</option><option value="white">Белые</option><option value="black">Чёрные</option></select>
   <select aria-label="Размер выборки" value={last} onChange={e=>setLast(e.target.value)}><option value="">Все партии</option><option value="25">25 последних</option><option value="50">50 последних</option><option value="100">100 последних</option></select>
   <label><input type="checkbox" checked={rated} onChange={e=>setRated(e.target.checked)}/> Только рейтинговые</label>
  </section>
  <Notice text={note}/>
  <nav className="dna-tabs">{([['style','Профиль стиля'],['evolution','Эволюция стиля'],['practical','Практическая сила']] as const).map(([key,label])=><button key={key} className={'btn '+(tab===key?'primary':'')} onClick={()=>setTab(key)} aria-pressed={tab===key}>{label}</button>)}</nav>
  {p?.needs_username&&<Notice text="Укажите игровой ник в настройках, чтобы выделить ваши решения."/>}
  {tab!=='practical'&&!p&&<Loading error={style.error}/>}
  {tab==='style'&&p&&<>
   <section className="panel">
    <h2>Характер решений</h2>
    <p className="muted">{p.n_choice_points} точек выбора · {p.n_games} партий с выбором · обработано {p.processed_games} из {p.selected_games} · достоверность: {conf(p.confidence)}</p>
    <p>{p.note_ru} Вынужденные ходы, дебют, матовые и предрешённые позиции исключаются. При отсутствии данных — прочерк.</p>
    {p.n_choice_points<30?<Notice text="Недостаточно наблюдений для устойчивых выводов. Проанализируйте больше партий с MultiPV ≥ 2."/>:<p>Наиболее выраженные смещения: {extreme.map(a=>(p.dimensions[a.key]??50)>=50?a.right:a.left).join(' · ')}. Это наблюдаемые тенденции, не оценка силы.</p>}
    <div className="dna-axis-grid">{axes.map(a=><Scale key={a.key} axis={a} value={p.dimensions[a.key]??null} n={p.n_choice_points}/>)}</div>
   </section>
   <section className="panel">
    <h2>Предпочтение против эффективности</h2><p className="muted">50 — выбор пропорционален доступным вариантам. Эффективность — строгая точность фактически выбранных ходов.</p>
    <div style={{width:'100%',height:300}}><ResponsiveContainer><BarChart data={Object.values(p.preference_vs_eff)} layout="vertical" margin={{left:8,right:20}}><CartesianGrid stroke="#293041" strokeDasharray="3 3"/><XAxis type="number" domain={[0,100]} stroke="#929caf"/><YAxis type="category" dataKey="label_ru" width={155} stroke="#929caf"/><Tooltip contentStyle={tooltip}/><Legend/><Bar dataKey="preference_score" name="Предпочтение" fill="#818cf8"/><Bar dataKey="effectiveness_score" name="Эффективность" fill="#34d399"/></BarChart></ResponsiveContainer></div>
    {Object.values(p.preference_vs_eff).map(x=><p key={x.label_ru}><strong>{x.label_ru}</strong> · n = {x.n_samples} · доступно в {x.n_opportunities} позициях. {x.insight_ru}</p>)}
   </section>
   <section className="panel"><h2>Стилевые эталоны мастеров</h2><p>{p.disclaimer_ru}</p>
    {p.master_similarity.length===0?<p className="muted">Сопоставимых эталонов пока нет. Рассчитано эталонов: {p.master_baseline_count}. Нужны минимум 30 точек выбора у игрока и мастера. Расчёт: <code>python scripts/seed_master_styles.py</code> из backend.</p>:p.master_similarity.map(m=><div className="dna-master" key={m.master_name}><strong>{m.label_ru}</strong><span>{(m.similarity*100).toFixed(1)}% косинусного сходства · {m.n_games} партий · {m.n_choice_points} решений · {conf(m.confidence)}</span><small>{m.description}</small></div>)}
   </section>
  </>}
  {tab==='evolution'&&p&&<section className="panel"><h2>Эволюция стиля</h2>
    <select aria-label="Период" value={window} onChange={e=>setWindow(e.target.value)}><option value="month">По месяцам</option><option value="25">По 25 партий</option></select>
    <p className="muted">Пропуски означают отсутствие точек выбора. Малая выборка может давать шум.</p>
    <div style={{width:'100%',height:340}}><ResponsiveContainer><LineChart data={trajectory}><CartesianGrid stroke="#293041" strokeDasharray="3 3"/><XAxis dataKey="period" stroke="#929caf"/><YAxis domain={[0,100]} stroke="#929caf"/><Tooltip contentStyle={tooltip}/><Legend/><Line dataKey="attack" name="Агрессивность" stroke="#f87171" strokeWidth={2}/><Line dataKey="positional" name="Позиционность" stroke="#818cf8" strokeWidth={2}/><Line dataKey="prophylaxis" name="Профилактичность" stroke="#34d399" strokeWidth={2}/><Line dataKey="simplify" name="Упрощение" stroke="#fbbf24" strokeWidth={2}/></LineChart></ResponsiveContainer></div>
    <div className="dna-samples">{p.evolution.map(e=><span key={e.period_key}>{e.period_key}: {e.n_games} партий, n={e.n_choice_points} ({conf(e.confidence)})</span>)}</div>
  </section>}
  {tab==='practical'&&!r&&<Loading error={practical.error}/>}
  {tab==='practical'&&r&&<>
   <section className="panel"><h2>Индекс сложности позиции</h2><div className="dna-index">{fmt(r.complexity_index)} <small>/ 100</small></div>
    <p>Выборка: {r.complexity_n} позиций · полных обзоров: {r.n_games}/{r.selected_games}. Учитываются приемлемые варианты, отрыв первой линии, угрозы и доступная волатильность.</p>
    <button className="btn" disabled={busy} onClick={refine}>Уточнить до 25 критических позиций · MultiPV=5</button>
   </section>
   <div className="dna-metrics">{Object.entries(metricLabels).map(([key,[label,desc]])=><section className="panel" key={key}><small>{label}</small><div className="dna-index">{fmt(r.metrics[key])}<small> / 100</small></div><p>{desc}</p><small className="muted">n = {r.sample_sizes[key]??0}</small></section>)}</div>
   <p className="muted">{r.normalization_note} Нормализованные индексы не являются наблюдаемой частотой.</p>
   <section className="panel"><h2>Профиль сопротивления</h2><p className="muted">Строгая точность по диапазонам оценки в перспективе игрока; без поправки на рейтинг.</p>
    <div style={{width:'100%',height:240}}><ResponsiveContainer><BarChart data={r.resistance_profile}><CartesianGrid stroke="#293041" strokeDasharray="3 3"/><XAxis dataKey="range" stroke="#929caf"/><YAxis domain={[0,100]} stroke="#929caf"/><Tooltip contentStyle={tooltip}/><Bar dataKey="accuracy" name="Точность" fill="#34d399"/></BarChart></ResponsiveContainer></div>
    <p>{r.resistance_profile.map(x=>x.range+' сп: n='+x.n).join(' · ')}</p>
   </section>
   <section className="panel"><h2>Самые сложные проблемы, созданные соперникам</h2>{!r.examples.length&&<p className="muted">Нет подтверждённых примеров с достаточным MultiPV.</p>}{r.examples.map(x=><a className="row-link" key={x.game_id+'-'+x.ply} href={'#game/'+x.game_id+'/'+(x.ply-1)}><span>Партия №{x.game_id} · после {x.san} · отрыв {x.gap} сп · сложность {fmt(x.complexity)}{x.opponent_error?' · соперник зевнул':''}</span><span>Разобрать →</span></a>)}</section>
  </>}
 </>
}
