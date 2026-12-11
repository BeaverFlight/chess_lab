import {useState} from 'react'
import {api,message,useData} from '../api/client'
import {Header,Loading,Notice} from '../components/ui'
import {AtlasCard,ExampleLink,sourceLabels,tagLabels,type AtlasItem,type AtlasResult,type Example,type Lab} from '../components/PositionIntelligence'

type Catalog={positions:number;structures:string[];materials:string[];tags:string[];sources:string[]}
type Chapter={id:number;title:string;summary_md:string;sections:{plan:string;n:number;lab:Lab;examples:Example[];repertoire:AtlasItem[];practice:string;note:string}}
const presets=[['balanced','Сбалансированный'],['structure_first','Пешечная структура'],['piece_activity','Активность фигур'],['king_attack','Атака на короля'],['tactical','Тактический профиль']]
export default function Atlas({initialFen=''}:{initialFen?:string}){
  const [tab,setTab]=useState('atlas'),[fen,setFen]=useState(initialFen),[mode,setMode]=useState('similar'),[phase,setPhase]=useState(''),
    [structure,setStructure]=useState(''),[material,setMaterial]=useState(''),[piece,setPiece]=useState(''),[preset,setPreset]=useState('balanced'),
    [tags,setTags]=useState<string[]>([]),[sources,setSources]=useState<string[]>([]),[items,setItems]=useState<AtlasItem[]>([]),
    [searched,setSearched]=useState(false),[searchStats,setSearchStats]=useState(''),[note,setNote]=useState(''),[busy,setBusy]=useState(false)
  const catalog=useData<Catalog>('/atlas/catalog')
  const chapters=useData<Chapter[]>('/textbook')
  async function act(fn:()=>Promise<void>){setBusy(true);setNote('');try{await fn()}catch(e){setNote(message(e))}finally{setBusy(false)}}
  function find(){void act(async()=>{const result=await api<AtlasResult>('/atlas/search','POST',{fen:fen.trim()||null,mode,phase,pawn_structure:structure,material_bucket:material,piece,preset,tags,sources});setItems(result.items);setSearched(true);setSearchStats("Время поиска: "+result.elapsed_ms+" мс"+(result.candidate_count!==null?" · кандидатов: "+result.candidate_count:""))})}
  function reindex(){void act(async()=>{const result=await api<{positions:number;changed:number;skipped:number;findings:number;errors:unknown[];error_count:number;elapsed_ms:number;removed:number}>('/atlas/reindex','POST');setNote('Позиций: '+result.positions+' · обновлено источников: '+result.changed+' · без изменений: '+result.skipped+' · находок: '+result.findings+' · ошибок: '+result.error_count+' · удалено источников: '+result.removed+' · '+Math.round(result.elapsed_ms/1000)+' с');catalog.refresh()})}
  function rebuild(){void act(async()=>{await api('/textbook/rebuild','POST');chapters.refresh();setNote('Учебник обновлён')})}
  function toggle(values:string[],value:string,set:(v:string[])=>void){set(values.includes(value)?values.filter(x=>x!==value):[...values,value])}
  return <>
    <Header title="Атлас и Учебник" description="Поиск по шахматным признакам без повторного анализа Stockfish."/>
    <nav className="analytics-tabs"><button aria-pressed={tab==='atlas'} onClick={()=>setTab('atlas')}>Поиск по Атласу</button><button aria-pressed={tab==='book'} onClick={()=>setTab('book')}>Личный учебник</button></nav>
    <Notice text={note}/>
    {tab==='atlas'?<>
      <section className="panel form">
        <div className="spread"><h2>Индекс позиций · {catalog.data?.positions??'—'}</h2><button disabled={busy} onClick={reindex}>{busy?'Выполняется…':'Индексировать базу'}</button></div>
        <small>Признаки и проценты сходства — эвристики, не оценка движка. Первая индексация большой библиотеки может занять значительное время.</small>
        {catalog.error&&<Notice text={catalog.error}/>}
        <label>FEN<textarea rows={2} value={fen} onChange={e=>setFen(e.target.value)} placeholder="Вставьте FEN позиции или выберите фильтры"/></label>
        <div className="toolbar">
          <label>Поиск <select value={mode} onChange={e=>setMode(e.target.value)}>{[['similar','Похожие'],['exact','Точный'],['structural','Структурный'],['tags','По тегам']].map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
          <label>Фаза <select value={phase} onChange={e=>setPhase(e.target.value)}><option value="">Все</option>{['Дебют','Миттельшпиль','Эндшпиль'].map(v=><option key={v}>{v}</option>)}</select></label>
          <label>Структура <select value={structure} onChange={e=>setStructure(e.target.value)}><option value="">Все</option>{catalog.data?.structures.map(v=><option key={v}>{v}</option>)}</select></label>
          <label>Материал <select value={material} onChange={e=>setMaterial(e.target.value)}><option value="">Все</option>{catalog.data?.materials.map(v=><option key={v}>{v}</option>)}</select></label>
          <label>Фигура <select value={piece} onChange={e=>setPiece(e.target.value)}><option value="">Все</option>{[['B','Слон'],['N','Конь'],['R','Ладья'],['Q','Ферзь'],['P','Пешка'],['K','Король']].map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
          <label>Режим сходства <select value={preset} onChange={e=>setPreset(e.target.value)}>{presets.map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
        </div>
        <div className="toolbar">{Object.entries(sourceLabels).map(([id,label])=><label className="check-label" key={id}><input type="checkbox" checked={sources.includes(id)} onChange={()=>toggle(sources,id,setSources)}/>{label}</label>)}</div>
        <div className="toolbar">{catalog.data?.tags.map(id=><label className="check-label" key={id}><input type="checkbox" checked={tags.includes(id)} onChange={()=>toggle(tags,id,setTags)}/>{tagLabels[id]||id}</label>)}</div>
        <button disabled={busy||(mode==='exact'&&!fen.trim())} onClick={find}>Найти позиции</button>
      </section>
      {searched&&<small>{searchStats}</small>}
      {searched&&!items.length&&<p>По этим условиям ничего не найдено. Измените фильтры или индексируйте базу.</p>}
      <div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(250px,1fr))',gap:12}}>{items.map(item=><AtlasCard key={item.id} item={item}/>)}</div>
    </>:<>
      <section className="panel"><div className="spread"><h2>Личный учебник</h2><button disabled={busy} onClick={rebuild}>{busy?'Обновление…':'Обновить учебник'}</button></div><p>Главы формируются из ваших индексированных партий, позиционных наблюдений и учебных примеров. Сначала обновите Атлас.</p></section>
      {chapters.data?chapters.data.map(c=><details className="panel" key={c.id}><summary><strong>{c.title}</strong> · n={c.sections.n}</summary>
        <p>{c.summary_md}</p><small>{c.sections.note}</small>
        {c.sections.lab.scores.map(s=><div className="spread" key={s.name}><span>{s.name} · n={s.n}</span><b>{s.value??'—'}</b></div>)}
        {c.sections.examples.map(e=><section key={e.game_id+'/'+e.ply} className="panel"><ExampleLink example={e}/>
          <h3>Похожие позиции мастеров</h3><div className="analytics-layout">{e.models?.map(i=><AtlasCard key={i.id} compact item={i}/>)}</div>
          <h3>Учебные позиции</h3><div className="analytics-layout">{e.exercises?.map(i=><AtlasCard key={i.id} compact item={i}/>)}</div></section>)}
        {c.sections.repertoire.map(i=><AtlasCard key={i.id} item={i}/>)}
        <a href={c.sections.practice}>Перейти к тренировкам</a>
      </details>):<Loading error={chapters.error}/>}
      {chapters.data?.length===0&&<p>Учебник ещё не сформирован.</p>}
    </>}
  </>
}
