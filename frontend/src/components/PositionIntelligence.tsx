import { useState } from 'react'
import { api, message, useData } from '../api/client'
import { ChessBoard } from './ChessBoard'
import { Loading, Notice } from './ui'

export const axes: Record<string,string> = {
  activity:'Активность', bishop_quality:'Слоны', knight_quality:'Кони', rook_quality:'Ладьи',
  king_safety:'Король', pawn_structure:'Пешечная структура', space:'Пространство',
  center_control:'Центр', coordination:'Координация', development:'Развитие',
}
export const sourceLabels: Record<string,string> = {game:'Мои партии',master:'Мастера',puzzle:'Задачи',repertoire:'Репертуар',study:'Книги',sparring:'Спарринги'}
export const tagLabels: Record<string,string> = {bad_bishop:'Плохой слон',good_bishop:'Хороший слон',bishop_pair:'Пара слонов',knight_outpost:'Форпост',knight_on_rim:'Конь на краю',rook_open_file:'Открытая линия',rook_7th_rank:'Ладья на седьмой',weak_king:'Слабый король',iqp:'Изолированная ферзевая',passed_pawn:'Проходная пешка',doubled_pawns:'Сдвоенные пешки',passive_pieces:'Пассивные фигуры'}
export type Occurrence = {source_type:string;source_id:number;ply:number;side:string;extra:{title?:string;table?:string;id?:number;game_id?:number;position_id?:number}}
export type AtlasItem = {id:number;fen_sample:string;phase:string;pawn_structure:string;material_bucket:string;similarity:number|null;reasons:string[];occurrences:Occurrence[];tags:{tag:string;side:string}[]}
export type AtlasResult={items:AtlasItem[];note:string;candidate_count:number|null;elapsed_ms:number}
type Finding={detector_id:string;title:string;affected_squares:string[];alt_move_uci:string;alt_move_san:string;eval_diff_cp:number;explanation:string;feature_delta:{axis:string;delta:number;alternative_gap:number}}
type Consequences={fen:string;played:string;side:'white'|'black';before:Record<string,number>;after:Record<string,number>;delta:Record<string,number>;note:string;findings:Finding[]}
export type Example={game_id:number;ply:number;fen:string;san:string;title:string;eval_diff_cp:number;alt_move_san?:string;models?:AtlasItem[];exercises?:AtlasItem[]}
export type Lab={piece:string;title:string;n:number;scores:{name:string;value:number|null;n:number}[];summary:string;examples:Example[];note:string}

export function occurrenceHref(o:Occurrence,fen:string){
  if(o.source_type==='game') return '#game/'+o.source_id+'/'+o.ply
  if(o.source_type==='master') return '#master-games/'+o.source_id
  if(o.source_type==='puzzle'&&o.extra.table&&o.extra.id!==undefined){
    const table=o.extra.table,id=o.extra.id
    if(table==='lib_puzzles'||table==='puzzles') return '#atlas-training/puzzle/'+(table==='lib_puzzles'?'lib:':'personal:')+id
    const modes:Record<string,string>={endgame_lessons:'endgame',exchange_drills:'exchange',blunder_drills:'blunder',prophylaxis_drills:'prophylaxis',evaluation_drills:'evaluation'}
    const mode=modes[table.replace(/^own_/,'')]
    if(mode) return '#atlas-training/'+mode+'/'+(table.startsWith('own_')?-id:id)
  }
  if(o.source_type==='sparring'&&o.extra.game_id) return '#game/'+o.extra.game_id+'/'+o.ply
  if(o.source_type==='study'||(o.source_type==='repertoire'&&o.source_id>0)) return '#'+(o.source_type==='study'?'chapter':'line')+'/'+o.source_id
  if(o.source_type==='sparring'&&o.source_id>0) return '#sparring/'+o.source_id
  return '#sandbox/'+encodeURIComponent(fen)
}

export function AtlasCard({item,compact=false}:{item:AtlasItem;compact?:boolean}){
  return <article className="panel" style={{minWidth:0}}>
    <div className="spread"><strong>{item.phase}</strong>{item.similarity!==null&&<b className="mint">{item.similarity}%</b>}</div>
    <small>{item.pawn_structure} · {item.material_bucket}</small>
    <div style={{maxWidth:compact?180:260,margin:'10px auto'}}><ChessBoard fen={item.fen_sample} side={item.fen_sample.split(' ')[1]==='b'?'black':'white'}/></div>
    <p className="muted">{item.reasons.join(' · ')}</p>
    {!compact&&<p>{item.tags.map(t=>(tagLabels[t.tag]||t.tag)+' ('+(t.side==='white'?'б':'ч')+')').join(' · ')}</p>}
    {item.occurrences.slice(0,compact?2:5).map(o=><div key={o.source_type+'/'+o.source_id+'/'+o.ply}>
      <a href={occurrenceHref(o,item.fen_sample)}>{sourceLabels[o.source_type]}: {o.extra.title||('№'+o.source_id)} · {o.ply} п/х</a>
      {o.source_type==='master'&&<> · <a href={'#sandbox/'+encodeURIComponent(item.fen_sample)}>Точная позиция</a></>}
      {o.source_type==='puzzle'&&<> · <a href={occurrenceHref(o,item.fen_sample)}>Решить</a></>}
    </div>)}
    <a href={'#sandbox/'+encodeURIComponent(item.fen_sample)}>Открыть позицию</a>
  </article>
}

export function ExampleLink({example}:{example:Example}){
  return <a className="block" href={'#game/'+example.game_id+'/'+Math.max(0,example.ply-1)}>
    №{example.game_id} · {example.san} · {example.title} · потеря {example.eval_diff_cp} сп
    {example.alt_move_san?' · лучше '+example.alt_move_san:''}
  </a>
}

function MoveConsequences({gameId,ply}:{gameId:number;ply:number}){
  const result=useData<Consequences>('/atlas/game/'+gameId+'/'+ply)
  if(!result.data) return <Loading error={result.error}/>
  const d=result.data
  return <>
    <h3>Последствия следующего сыгранного хода</h3><small>{d.note}</small>
    {Object.entries(d.delta).map(([k,delta])=><div key={k} style={{margin:'8px 0'}}>
      <div className="spread"><span>{axes[k]||k}</span><b className={delta>=0?'mint':'negative'}>{d.before[k]} → {d.after[k]} ({delta>0?'+':''}{delta})</b></div>
      <div style={{background:'#35353f',height:5,borderRadius:4,marginTop:3}}><div style={{width:d.before[k]+'%',background:'#858596',height:5,borderRadius:4}}/></div>
      <div style={{background:'#35353f',height:5,borderRadius:4,marginTop:3}}><div style={{width:d.after[k]+'%',background:delta>=0?'#00b991':'#ee7169',height:5,borderRadius:4}}/></div>
    </div>)}
    {d.findings.length===0&&<p className="muted">Нет подтверждённых позиционных ошибок на этом ходе (нужны сохранённые спокойные варианты).</p>}
    {d.findings.map(f=><article className="data-row" style={{display:'block'}} key={f.detector_id}>
      <strong>{f.title}</strong><p>{f.explanation}</p>
      <p>Альтернатива: {f.alt_move_san} · потеря {f.eval_diff_cp} сп · разница признака {f.feature_delta.alternative_gap}</p>
      <div style={{maxWidth:200,margin:'8px auto'}}><ChessBoard fen={d.fen} side={d.side} marks={[...f.affected_squares.map(orig=>({orig,brush:'red'})),{orig:f.alt_move_uci.slice(0,2),dest:f.alt_move_uci.slice(2,4),brush:'green'}]}/></div>
    </article>)}
  </>
}

export function PositionIntelligence({gameId,ply,fen}:{gameId:number;ply?:number;fen:string}){
  const [related,setRelated]=useState<AtlasResult>(),[busy,setBusy]=useState(false),[note,setNote]=useState('')
  async function find(){
    setBusy(true);setNote('')
    try{setRelated(await api<AtlasResult>('/atlas/related?fen='+encodeURIComponent(fen)+'&game_id='+gameId))}catch(e){setNote(message(e))}finally{setBusy(false)}
  }
  return <section className="panel"><h2>Позиционные последствия хода</h2>
    {ply!==undefined&&<MoveConsequences gameId={gameId} ply={ply}/>}
    <button disabled={busy} onClick={()=>void find()}>{busy?'Поиск…':'Похожие позиции в Атласе'}</button>
    <Notice text={note}/>
    {related&&<>{!related.items.length&&<p>Нет похожих позиций. Индексируйте базу в Атласе.</p>}{related.items.map(item=><AtlasCard compact key={item.id} item={item}/>)}</>}
    <a href={'#atlas/'+encodeURIComponent(fen)}>Открыть полный поиск</a>
  </section>
}

export function PieceLabs({query}:{query:string}){
  const [piece,setPiece]=useState('B')
  const result=useData<Lab>('/analytics/piece-lab/'+piece+'?'+query)
  return <section className="panel"><h2>Лаборатории фигур</h2>
    <nav className="analytics-tabs">{[['B','♗ Слон'],['N','♘ Конь'],['R','♖ Ладья'],['Q','♕ Ферзь'],['P','♙ Пешки'],['K','♔ Король']].map(([id,label])=><button key={id} aria-pressed={piece===id} onClick={()=>setPiece(id)}>{label}</button>)}</nav>
    {result.data?<><h3>{result.data.title} · n={result.data.n}</h3><p>{result.data.summary}</p>
      <small>{result.data.note} N — число наблюдений, а не оценка рейтинга.</small>
      {result.data.scores.map(s=><div key={s.name} style={{margin:'12px 0'}}><div className="spread"><span>{s.name} · n={s.n}</span><b>{s.value??'—'}</b></div>
        {s.value!==null&&<div style={{background:'#35353f',height:8,borderRadius:4}}><div style={{width:s.value+'%',height:8,background:'#00b991',borderRadius:4}}/></div>}</div>)}
      <h3>Примеры из партий</h3>{result.data.examples.map(e=><ExampleLink key={e.game_id+'/'+e.ply} example={e}/>)}
      {!result.data.n&&<a href="#atlas">Индексировать базу</a>}
    </>:<Loading error={result.error}/>}
  </section>
}
