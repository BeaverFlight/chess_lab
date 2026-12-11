"""Profile-specific sample-based scores, never substitute missing observations with 0."""
import json
from collections import defaultdict
from statistics import fmean

from app.db.database import db
from app.engine.position_features import NOTE, clamp
from app.services.analytics import selected_games

LABELS={
    "B":("Открытые диагонали","Сохранение активности","Выгодные размены","Игра с парой слонов","Выход из пассивности","Координация с пешками"),
    "N":("Форпосты","Безопасные поля","Эффективность маршрутов","Дисциплина края","Преодоление пешечных барьеров","Размены со слонами"),
    "R":("Открытые линии","Вторжение на седьмую","Сдвоение ладей","Своевременный ввод","Точность в ладейниках","Безопасная мобильность"),
    "Q":("Дисциплина раннего выхода","Безопасная активность","Координация","Точность размена ферзей","Сохранение темпа","Централизация"),
    "P":("Контроль центра","Сохранность структуры","Реализация проходных","Сохранность щита","Пешечные прорывы","Связность пешек"),
    "K":("Своевременная рокировка","Безопасность в миттельшпиле","Наличие форточки","Активность в эндшпиле","Защита пешками","Точность ходов королём"),
}
NAMES={"B":"Слон","N":"Конь","R":"Ладья","Q":"Ферзь","P":"Пешки","K":"Король"}
DETECTORS={
    "B":("passive_bishop_locked","good_bishop_traded","missed_quiet_improvement"),
    "N":("knight_on_rim_passive","missed_outpost","missed_quiet_improvement"),
    "R":("missed_open_file","missed_quiet_improvement"),
    "Q":("piece_left_uncoordinated","missed_quiet_improvement"),
    "P":("structural_damage","center_surrendered","king_shield_weakened"),
    "K":("king_shield_weakened","piece_left_uncoordinated"),
}


def mean(values):
    return fmean(values) if values else None


def piece_metrics(piece,before,after,side,move):
    a,b=before[side],after[side]
    p=[x for x in b["pieces"].values() if x["piece"]==piece]
    old=[x for x in a["pieces"].values() if x["piece"]==piece]
    s=b["scores"]
    moved=move["piece"].upper()==piece
    accuracy=move.get("strict_accuracy") if moved else None
    new_capture=len(p)<len(old)
    score=lambda key: mean([float(x.get(key,0))*100 for x in p])
    mobility=lambda cap: mean([clamp(100*x["safe_mobility"]/cap) for x in p])
    change=lambda axis: clamp(50+2*(s[axis]-a["scores"][axis]))
    if piece=="B":
        return [mean([clamp(x["diagonal"]*10) for x in p]), change("bishop_quality") if old and moved else None,
                accuracy if new_capture else None,s["bishop_quality"] if b["bishop_pair"] else None,
                change("bishop_quality") if any(x.get("bad") for x in old) else None,
                mean([100*(1-x["bad_index"]) for x in p])]
    if piece=="N":
        return [score("outpost"),mobility(6),accuracy,mean([100*(not x["rim"]) for x in p]),
                change("knight_quality") if moved else None,accuracy if new_capture else None]
    if piece=="R":
        return [score("open_file"),score("seventh"),score("connected") if len(p)>=2 else None,
                s["rook_quality"] if before["phase"]=="Миттельшпиль" and p else None,
                accuracy if before["phase"]=="Эндшпиль" and all(x["piece"]=="R" for x in a["pieces"].values()) else None,mobility(10)]
    if piece=="Q":
        return [100*(not b["early_queen"]) if before["phase"]=="Дебют" and p else None,mobility(16),
                score("protected"),accuracy if new_capture else None,accuracy,score("central")]
    if piece=="P":
        pa,pb=a["pawn_structure"],b["pawn_structure"]
        return [clamp(b["center"]["pawn_control"]*25),s["pawn_structure"] if moved else None,
                accuracy if moved and move["uci"][:2] in pa["passed"] else None,
                s["king_safety"] if moved and before["phase"]!="Эндшпиль" else None,
                accuracy if moved and move["uci"][2:4] in ("d4","d5","e4","e5","c4","c5","f4","f5") else None,
                clamp(100-15*max(0,pb["islands"]-1))]
    king=b["king"]
    k=king["square"]
    return [100*king["castled"] if before["phase"]=="Миттельшпиль" and before["phase_weight"]>=16 else None,
            s["king_safety"] if before["phase"]=="Миттельшпиль" else None,
            clamp(king["escape"]*50) if before["phase"]!="Эндшпиль" else None,
            clamp(100-20*(abs(ord(k[0])-ord("d"))+abs(int(k[1])-4))) if k and before["phase"]=="Эндшпиль" else None,
            clamp(len(king["shield"])*100/3) if before["phase"]!="Эндшпиль" else None,accuracy]


def report(piece,username,**selection):
    if piece not in LABELS:
        raise ValueError("Неизвестная фигура")
    samples=[[] for _ in range(6)]
    examples=[]
    counts=defaultdict(int)
    n=0
    with db() as conn:
        games=selected_games(conn,username,**selection)
        for game in games:
            side=("white" if game["white"].casefold()==username.casefold() else "black") if username else selection.get("side","")
            records=conn.execute("""SELECT m.*,r.strict_accuracy,r.cpl_loss,
                    f0.features_json AS before_features,f1.features_json AS after_features
                FROM moves m LEFT JOIN reviews r USING(game_id,ply)
                JOIN position_occurrences o0 ON o0.source_type='game' AND o0.source_id=m.game_id AND o0.ply=m.ply-1
                JOIN position_occurrences o1 ON o1.source_type='game' AND o1.source_id=m.game_id AND o1.ply=m.ply
                JOIN position_features f0 ON f0.position_id=o0.position_id
                JOIN position_features f1 ON f1.position_id=o1.position_id
                WHERE m.game_id=? AND (?='' OR m.side=?) ORDER BY m.ply""",(game["id"],side,side))
            for r in records:
                m=dict(r)
                before,after=(json.loads(m[key]) for key in ("before_features","after_features"))
                if piece in "BNRQ" and not any(p["piece"]==piece for p in before[m["side"]]["pieces"].values()):
                    continue
                metrics=piece_metrics(piece,before,after,m["side"],m)
                if any(v is not None for v in metrics):
                    n+=1
                for values,v in zip(samples,metrics):
                    if v is not None:
                        values.append(v)
                if m["piece"].upper()==piece and m["cpl_loss"] is not None:
                    examples.append(dict(game_id=game["id"],ply=m["ply"],fen=m["fen"],san=m["san"],
                                         severity=min(100,m["cpl_loss"]/2),title="Разобранный ход",eval_diff_cp=m["cpl_loss"]))
            for r in conn.execute("""SELECT p.*,m.fen,m.san FROM positional_findings p JOIN moves m USING(game_id,ply)
                WHERE game_id=? AND (?='' OR p.side=?)""",(game["id"],side,side)):
                if r["detector_id"] in DETECTORS[piece]:
                    evidence=json.loads(r["evidence_json"])
                    if r["detector_id"] in ("missed_quiet_improvement","piece_left_uncoordinated") and not any(x["piece"].upper()==piece for x in evidence["affected_pieces"]):
                        continue
                    counts[r["detector_id"]]+=1
                    examples.append({k:r[k] for k in ("game_id","ply","fen","san","severity","title","eval_diff_cp")})
    scores=[dict(name=label,value=round(fmean(values),1) if values else None,n=len(values)) for label,values in zip(LABELS[piece],samples)]
    weakest=min((s for s in scores if s["n"]>=5),key=lambda s:s["value"],default=None)
    summary=("Наиболее слабый наблюдаемый показатель: "+weakest["name"]+". Разберите примеры и сравните с альтернативами.") if weakest else "Недостаточно наблюдений. Индексируйте партии в Атласе и накопите примеры."
    ordered=sorted(examples,key=lambda x:(x["title"]=="Разобранный ход",-x["severity"],-x["game_id"],x["ply"]))
    unique={}
    for item in ordered:
        unique.setdefault((item["game_id"],item["ply"]),item)
        if len(unique)>=8:
            break
    return dict(piece=piece,title=NAMES[piece],n=n,scores=scores,summary=summary,examples=list(unique.values()),
                findings=dict(counts),is_heuristic=True,note=NOTE)
