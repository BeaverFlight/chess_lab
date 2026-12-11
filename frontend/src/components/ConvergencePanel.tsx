import { useState } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, message } from '../api/client'
import type { Move } from '../types'
export function ConvergencePanel({move,gameId}:{move:Move;gameId:number}) {
  const [note,setNote]=useState('')
  const trace=move.iterations_json??[], stability=move.stability_json??{}
  const volatility=stability.score_volatility
  const gap=trace.length?trace[trace.length-1]:undefined
  const stable=volatility!=null && volatility<15 && stability.best_move_switches===0 &&
    gap?.second_score_cp!=null && Math.abs(gap.score_cp-gap.second_score_cp)<40
  const chart=trace.map(p=>({...p,score:p.mate==null?p.score_cp/100:null}))
  return <details className="panel"><summary>Сходимость оценки</summary>
    {trace.length>0?<><p><strong>{volatility==null?'Недостаточно данных':stable?'Стабильная позиция':'Нестабильная позиция'}</strong> · оценка за белых</p>
      <div style={{width:'100%',height:180}}><ResponsiveContainer><LineChart data={chart}>
        <CartesianGrid stroke="#374151" strokeDasharray="3 3"/><XAxis dataKey="depth" stroke="#94a3b8"/><YAxis stroke="#94a3b8"/>
        <Tooltip contentStyle={{background:'#111827',border:'1px solid #475569'}} labelFormatter={v=>'Глубина '+v}/>
        <Line type="linear" dataKey="score" stroke="#60a5fa" name="Оценка, пешки" connectNulls={false}/>
      </LineChart></ResponsiveContainer></div>
      <p>Размах: {volatility??'—'} сп · Смены лучшего хода: {stability.best_move_switches??'—'} · Стабильность PV с глубины {stability.pv_stability_depth??'—'}</p>
      <p>Размах разрыва вариантов: {stability.critical_gap_stability??'—'} сп · Поиск: {stability.search_cost_ms??'—'} мс</p>
      {trace.some(p=>p.mate!=null)&&<small>Матовые оценки не отображаются как пешки.</small>}
    </>:<p>Нет сохранённой трассы. Старые оценки не содержат истории итераций.</p>}
    <button onClick={async()=>{try{const result=await api<{id:number}>('/engine/refinement/enqueue','POST',{game_id:gameId,ply:move.ply});setNote('Уточнение №'+result.id+' в очереди')}catch(e){setNote(message(e))}}}>Поставить позицию на уточнение</button>
    {note&&<p>{note}</p>}
  </details>
}
