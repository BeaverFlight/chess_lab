import { Header, Notice } from '../components/ui'
import { Tactics } from './training/Tactics'
import { Endgames } from './training/Endgames'
import { Exchanges } from './training/Exchanges'
import { Blunders, Prophylaxis } from './training/AttentionDrills'
import { Evaluation } from './training/Vision'

export default function AtlasPractice({kind,card}:{kind:string;card:string}){
  const id=Number(card)
  const titles:Record<string,string>={puzzle:'Тактическая задача',endgame:'Эндшпиль',exchange:'Размен',blunder:'Проверка зевка',prophylaxis:'Профилактика',evaluation:'Оценка позиции'}
  const valid=kind==='puzzle'?/^(lib|personal):[1-9][0-9]*$/.test(card):Number.isSafeInteger(id)&&id!==0
  return <>
    <Header title={titles[kind]||'Учебная позиция'} description="Упражнение, выбранное из Атласа." action={<a href="#atlas">К Атласу</a>}/>
    {!valid||!titles[kind]?<Notice text="Неизвестное упражнение"/>:
     kind==='puzzle'?<Tactics puzzleRef={card}/>:kind==='endgame'?<Endgames cardId={id}/>:kind==='exchange'?<Exchanges cardId={id}/>:kind==='blunder'?<Blunders cardId={id}/>:kind==='prophylaxis'?<Prophylaxis cardId={id}/>:<section className="panel"><Evaluation cardId={id}/></section>}
  </>
}
