import { useEffect, useState } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, message, useData } from '../api/client'
import type { Move, Settings } from '../types'
export function ConvergencePanel({move,gameId}:{move:Move;gameId:number}) {
  const [note,setNote]=useState('')
  const {data:profile}=useData<Settings>('/settings')
  type Refinement = {id:number;status:string;error?:string;result?:{iterations:NonNullable<Move['iterations_json']>;stability:NonNullable<Move['stability_json']>;depth:number}}
  const [items,setItems]=useState<Refinement[]>([])
  useEffect(()=>{
    let active=true
    const refresh=()=>api<Refinement[]>('/engine/refinement/status?game_id='+gameId+'&ply='+move.ply)
      .then(v=>{if(active)setItems(v)}).catch(e=>{if(active)setNote(message(e))})
    void refresh()
    const timer=window.setInterval(refresh,2000)
    return()=>{active=false;window.clearInterval(timer)}
  },[gameId,move.ply])
  const refined=items.find(v=>v.status==='done'&&v.result?.iterations?.length)
  const trace=refined?.result?.iterations??move.iterations_json??[], stability=refined?.result?.stability??move.stability_json??{}
  const volatility=stability.score_volatility
  const gap=trace.length?trace[trace.length-1]:undefined
  const unstable=(volatility!=null && volatility>=(profile?.adaptive_volatility_cp??40)) ||
    (!!gap && gap.second_score_cp!=null && Math.abs(gap.score_cp-gap.second_score_cp)>=(profile?.adaptive_gap_cp??120)) ||
    (!!gap && (stability.best_move_switches??0)>0 && stability.pv_stability_depth!=null &&
      gap.depth-stability.pv_stability_depth<(profile?.adaptive_recent_depths??3))
  const state=gap?.mate!=null || (gap && Math.abs(gap.score_cp)>900)?'Решающая оценка':
    unstable?'Есть признаки нестабильности':volatility==null?'Недостаточно данных':'Нет признаков для углубления'
  const chart=trace.map(p=>({...p,score:p.mate==null?p.score_cp/100:null}))
  return <details className="panel"><summary>Сходимость оценки</summary>
    {refined&&<small>Уточнённая трасса, глубина {refined.result?.depth}. Оценки партии не переписаны.</small>}
    {items[0]&&<p>Уточнение №{items[0].id}: {({pending:'В очереди',running:'Выполняется',done:'Завершено',failed:'Ошибка'} as Record<string,string>)[items[0].status]} {items[0].error??''}</p>}
    {trace.length>0?<><p><strong>{state}</strong> · оценка за белых</p><small>По текущим порогам адаптивного профиля, без сравнения с соседней позицией.</small>
      <div style={{width:'100%',height:180}}><ResponsiveContainer><LineChart data={chart}>
        <CartesianGrid stroke="#374151" strokeDasharray="3 3"/><XAxis dataKey="depth" stroke="#94a3b8"/><YAxis stroke="#94a3b8"/>
        <Tooltip contentStyle={{background:'#111827',border:'1px solid #475569'}} labelFormatter={v=>'Глубина '+v}/>
        <Line type="linear" dataKey="score" stroke="#60a5fa" name="Оценка, пешки" connectNulls={false}/>
      </LineChart></ResponsiveContainer></div>
      <p>Размах: {volatility??'—'} сп · Смены лучшего хода: {stability.best_move_switches??'—'} · Стабильность PV с глубины {stability.pv_stability_depth??'—'}</p>
      <p>Размах разрыва вариантов: {stability.critical_gap_stability??'—'} сп · Поиск: {stability.search_cost_ms??'—'} мс</p>
      {trace.some(p=>p.mate!=null)&&<small>Матовые оценки не отображаются как пешки.</small>}
    </>:<p>Нет сохранённой трассы. Старые оценки не содержат истории итераций.</p>}
    <button disabled={items[0]?.status==='pending'||items[0]?.status==='running'} onClick={async()=>{try{const result=await api<{id:number}>('/engine/refinement/enqueue','POST',{game_id:gameId,ply:move.ply});setNote('Уточнение №'+result.id+' в очереди')}catch(e){setNote(message(e))}}}>Поставить позицию на уточнение</button>
    {note&&<p>{note}</p>}
  </details>
}
