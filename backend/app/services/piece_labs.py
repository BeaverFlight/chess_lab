"""Profile-specific sample-based scores, never substitute missing observations with 0."""
import json
from collections import defaultdict
from statistics import fmean

import chess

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


FINDING_METRIC={
    "B":{"passive_bishop_locked":4,"good_bishop_traded":2,"missed_quiet_improvement":1},
    "N":{"knight_on_rim_passive":3,"missed_outpost":0,"missed_quiet_improvement":2},
    "R":{"missed_open_file":0,"missed_quiet_improvement":3},
    "Q":{"piece_left_uncoordinated":2,"missed_quiet_improvement":1},
    "P":{"structural_damage":1,"center_surrendered":0,"king_shield_weakened":3},
    "K":{"king_shield_weakened":1,"piece_left_uncoordinated":4},
}


def piece_metrics(piece,before,after,side,move):
    a,b=before[side],after[side]
    p=[x for x in b["pieces"].values() if x["piece"]==piece]
    old=[x for x in a["pieces"].values() if x["piece"]==piece]
    s=b["scores"]
    moved=move["piece"].upper()==piece
    accuracy=move.get("strict_accuracy") if moved else None
    origin,destination=move["uci"][:2],move["uci"][2:4]
    old_piece=a["pieces"].get(origin,{})
    new_piece=b["pieces"].get(destination,{})
    enemy=after["black" if side=="white" else "white"]
    exchange=False
    victim=None
    board=None
    if moved:
        board=chess.Board(move["fen"])
        played=board.parse_uci(move["uci"])
        victim=board.piece_type_at(played.to_square)
        exchange=bool(victim and move.get("next_uci") and move["next_uci"][2:4]==destination)
    score=lambda key: mean([float(x.get(key,0))*100 for x in p])
    mobility=lambda cap: mean([clamp(100*x["safe_mobility"]/cap) for x in p])
    change=lambda axis,base=50: clamp(base+2*(s[axis]-a["scores"][axis]))
    quality=lambda position: round(mean([position,accuracy]),1) if accuracy is not None else position
    mobility_change=new_piece.get("safe_mobility",0)-old_piece.get("safe_mobility",0)
    own_files=set(b["pawn_structure"].get("files",[]))
    enemy_files=set(enemy["pawn_structure"].get("files",[]))
    has_file=len(own_files|enemy_files)<8 if "files" in b["pawn_structure"] and "files" in enemy["pawn_structure"] else any(x.get("open_file") for x in p)
    if piece=="B":
        return [mean([clamp(x["diagonal"]*10) for x in p]),
                change("bishop_quality",75) if old and (moved or move["piece"]=="p") else None,
                accuracy if exchange and victim in (chess.BISHOP,chess.KNIGHT,chess.ROOK) else None,
                s["bishop_quality"] if b["bishop_pair"] else None,
                change("bishop_quality") if any(x.get("bad") for x in old) and (moved or move["piece"]=="p") else None,
                mean([100*(1-x["bad_index"]) for x in p])]
    if piece=="N":
        return [score("outpost"),mobility(6),
                quality(clamp(70+8*mobility_change+15*bool(new_piece.get("outpost")))) if moved else None,
                mean([100*(not x["rim"]) for x in p]),
                quality(clamp(55+10*mobility_change)) if moved and old_piece.get("safe_mobility",99)<=3 else None,
                accuracy if exchange and victim==chess.BISHOP else None]
    if piece=="R":
        target_rank="7" if side=="white" else "2"
        can_invade=any(x["seventh"] or any(cell[1]==target_rank for cell in x["safe_squares"]) for x in p)
        return [score("open_file") if has_file else None,score("seventh") if can_invade else None,
                score("doubled") if len(p)>=2 and has_file else None,
                s["rook_quality"] if before["phase"]=="Миттельшпиль" and p else None,
                accuracy if before["phase"]=="Эндшпиль" and all(x["piece"]=="R" for x in a["pieces"].values()) and all(x["piece"]=="R" for x in enemy["pieces"].values()) else None,
                mobility(10)]
    if piece=="Q":
        return [100*(not b["early_queen"]) if before["phase"]=="Дебют" and p else None,mobility(16),
                score("protected"),accuracy if exchange and victim==chess.QUEEN else None,
                quality(clamp(75+5*mobility_change-30*(destination in b["coordination"]["hanging"]))) if moved else None,
                score("central")]
    if piece=="P":
        pa,pb=a["pawn_structure"],b["pawn_structure"]
        return [clamp(b["center"]["pawn_control"]*25),s["pawn_structure"] if moved else None,
                quality(clamp(65+10*(int(destination[1])-int(origin[1]))*(1 if side=="white" else -1))) if moved and origin in pa["passed"] else None,
                s["king_safety"] if moved and before["phase"]!="Эндшпиль" and origin in a["king"]["shield"] else None,
                quality(change("center_control",75)) if moved and (destination in ("d4","d5","e4","e5","c4","c5","f4","f5") or victim) else None,
                clamp(100-15*max(0,pb["islands"]-1))]
    king=b["king"]
    k=king["square"]
    castling=quality(clamp(100-max(0,move["ply"]-20)*2)) if moved and board.is_castling(played) else None
    if castling is None and before["phase"]=="Дебют" and after["phase"]=="Миттельшпиль":
        castling=100*king["castled"]
    return [castling,
            s["king_safety"] if before["phase"]=="Миттельшпиль" else None,
            clamp(king.get("luft",king["escape"])*50) if before["phase"]!="Эндшпиль" and k and k[1] in ("1","8") else None,
            clamp(100-20*min(abs(ord(k[0])-ord(f))+abs(int(k[1])-r) for f in "de" for r in (4,5))) if k and before["phase"]=="Эндшпиль" else None,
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
            event_scores=defaultdict(dict)
            for r in conn.execute("""SELECT p.*,m.fen,m.san FROM positional_findings p JOIN moves m USING(game_id,ply)
                WHERE game_id=? AND (?='' OR p.side=?)""",(game["id"],side,side)):
                if r["detector_id"] not in DETECTORS[piece]:
                    continue
                evidence=json.loads(r["evidence_json"])
                if r["detector_id"] in ("missed_quiet_improvement","piece_left_uncoordinated") and not any(x["piece"].upper()==piece for x in evidence["affected_pieces"]):
                    continue
                counts[r["detector_id"]]+=1
                idx=FINDING_METRIC[piece][r["detector_id"]]
                event_scores[r["ply"]][idx]=min(event_scores[r["ply"]].get(idx,100),clamp(100-r["severity"]))
                examples.append({k:r[k] for k in ("game_id","ply","fen","san","severity","title","eval_diff_cp")})
            records=conn.execute("""SELECT m.*,r.strict_accuracy,r.cpl_loss,nm.uci AS next_uci,
                    f0.features_json AS before_features,f1.features_json AS after_features
                FROM moves m LEFT JOIN reviews r USING(game_id,ply)
                LEFT JOIN moves nm ON nm.game_id=m.game_id AND nm.ply=m.ply+1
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
                for i,value in event_scores[m["ply"]].items():
                    metrics[i]=min(metrics[i],value) if metrics[i] is not None else value
                if any(v is not None for v in metrics):
                    n+=1
                for values,v in zip(samples,metrics):
                    if v is not None:
                        values.append(v)
                if m["piece"].upper()==piece and m["cpl_loss"] is not None:
                    examples.append(dict(game_id=game["id"],ply=m["ply"],fen=m["fen"],san=m["san"],
                                         severity=min(100,m["cpl_loss"]/2),title="Разобранный ход",eval_diff_cp=m["cpl_loss"]))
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
                findings=dict(counts),is_heuristic=True,note=NOTE+' Субоценки основаны на наблюдениях геометрии, точности сохранённых разборов и подтверждённых позиционных находках; — означает недостаток данных.')
