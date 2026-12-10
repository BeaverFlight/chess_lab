import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import fmean

from app.db.database import db
from app.engine.evaluator import win_percent
from app.engine.scores import summary

PIECES = {"p":"Пешка","n":"Конь","b":"Слон","r":"Ладья","q":"Ферзь","k":"Король"}


def selected_games(conn, username, category="", side="", rated_only=True, min_moves=8, last_n=None, days=0):
    conditions, args = ["ply_count>=?"], [min_moves*2-1]
    if username:
        colors = [side] if side in ("white","black") else ["white","black"]
        conditions.append("("+" OR ".join(f"{c}=? COLLATE NOCASE" for c in colors)+")")
        args.extend([username]*len(colors))
    if category:
        conditions.append("category=?");args.append(category)
    if rated_only:
        conditions.append("is_rated=1")
    if days:
        conditions.append("played>=? AND substr(played,1,4) GLOB '[0-9][0-9][0-9][0-9]'")
        args.append((datetime.now(timezone.utc)-timedelta(days=days)).date().isoformat())
    sql="SELECT id,white,black,result,played,opening,category,reviewed FROM games WHERE "+" AND ".join(conditions)+" ORDER BY played DESC,id DESC LIMIT ?"
    return [dict(r) for r in conn.execute(sql,(*args,last_n or -1))][::-1]


def buckets(groups):
    return [dict(name=k,n=len(items),value=round(fmean(m["strict_accuracy"] for m in items),1),
                 blunder_rate=round(100*fmean(m["label"]=="Зевок" for m in items),1))
            for k,items in groups.items()]


def examples(moves):
    unique={}
    for m in sorted(moves,key=lambda m:-m["cpl_loss"]):
        unique.setdefault(m["game_id"],{k:m[k] for k in ("game_id","ply","san","best","cpl_loss","fen")})
        if len(unique)==5:break
    return list(unique.values())


def losses(moves):
    return dict(count=len(moves),average_loss=round(fmean(m["cpl_loss"] for m in moves),1) if moves else None,
                examples=examples(moves))


def report(username, category="", side="", rated_only=True, min_moves=8, last_n=None, days=0):
    own, opponent, critical, sessions, blown = [],[],[],[],[]
    groups={k:defaultdict(list) for k in ("phase","piece","time","days","spent","session_position")}
    labels, motifs, results, matrix = Counter(),Counter(),Counter(),Counter()
    reasons, openings = defaultdict(list),defaultdict(Counter)
    bad = []
    streak, previous = 0,None
    streaks={"После 3+ побед":[],"После 2+ поражений":[]}
    with db() as conn:
        games=selected_games(conn,username,category,side,rated_only,min_moves,last_n,days)
        for game in games:
            player = ("white" if game["white"].casefold()==username.casefold() else "black") if username else side
            result=game["result"]
            won = (result,player) in {("1-0","white"),("0-1","black")}
            drawn=result=="1/2-1/2"
            outcome = "Без результата" if result=="*" else "Ничья" if drawn else (
                ("Победа" if won else "Поражение") if player else ("Победа белых" if result=="1-0" else "Победа чёрных"))
            results[outcome]+=1; openings[game["opening"]][outcome]+=1
            if player and result!="*":
                if streak>=3:streaks["После 3+ побед"].append(won)
                if streak<=-2:streaks["После 2+ поражений"].append(won)
                streak=max(0,streak)+1 if won else 0 if drawn else min(0,streak)-1
            try:
                moment=datetime.fromisoformat(game["played"]) if " " in game["played"] else None
            except ValueError:moment=None
            slot=None
            if moment:
                if previous is None or (moment-previous).total_seconds()>1800:
                    sessions.append(dict(start=game["played"],games=0,wins=0))
                sessions[-1]["games"]+=1;sessions[-1]["wins"]+=int(won)
                slot=min(4,sessions[-1]["games"]);previous=moment
            records=conn.execute("""SELECT r.*,m.side,m.phase,m.piece,m.fen,m.san,m.spent,m.clock,m.psych_tags
                FROM reviews r JOIN moves m USING(game_id,ply) WHERE game_id=? AND cp_before IS NOT NULL ORDER BY ply""",(game["id"],))
            peak=0; drop=None;last_ply=0
            for row in records:
                m=dict(row); last_ply=m["ply"]
                if player:
                    sign=1 if player=="white" else -1
                    pre,post=(win_percent(sign*m[k]) for k in ("cp_before","cp"))
                    peak=max(peak,pre,post)
                    if post>=80:drop=None
                    elif pre>=80:drop=m["ply"]
                if player and player!=m["side"]:
                    opponent.append(m);continue
                own.append(m)
                labels[m["label"]]+=1;motifs.update(json.loads(m["motifs"]))
                for group,key in (("phase",m["phase"]),("piece",PIECES[m["piece"]]),("days",game["played"][:10])):
                    groups[group][key].append(m)
                if m["clock"] is not None:
                    t=m["clock"];groups["time"]["< 10 сек" if t<10 else "10–59 сек" if t<60 else "1–5 мин" if t<300 else "5+ мин"].append(m)
                if m["spent"] is not None:
                    t=m["spent"];groups["spent"]["≤ 3 с" if t<=3 else "4–15 с" if t<=15 else "16–30 с" if t<=30 else "> 30 с"].append(m)
                if slot:groups["session_position"][str(slot)+("+" if slot==4 else "-я")].append(m)
                for field in ("allowed_motifs","missed_motifs"):
                    for tag in json.loads(m[field]):
                        reasons[field,tag].append(m)
                        for psych in json.loads(m["psych_tags"]):matrix[tag,psych]+=1
                if m["is_bad_exchange"]:bad.append(m)
                if m["loss"]>=5 or m["cpl_loss"]>=100:
                    critical.append({**{k:m[k] for k in ("game_id","ply","san","label","loss","cpl_loss","fen","best")},"white":game["white"],"black":game["black"]})
            if player and not won and result!="*" and peak>=80:
                blown.append(dict(game_id=game["id"],side=player,players=game["white"]+" — "+game["black"],
                                  peak_win_pct=round(peak,1),ply=drop or last_ply,ended_with_advantage=drop is None))
    scores=summary(own); opp=summary(opponent)["strict_accuracy"]
    return {**scores,"opp_accuracy":opp,"accuracy_edge":round(scores["strict_accuracy"]-opp,2) if own and opp is not None else None,
            "games":len(games),"reviewed":sum(g["reviewed"] for g in games),"moves":len(own),"accuracy":scores["practical_accuracy"],
            "personal":bool(username),"results":results,"labels":labels,"motifs":motifs,"sessions":sessions[::-1][:30],
            "blown_wins":blown[::-1],"critical":sorted(critical,key=lambda m:-m["cpl_loss"])[:10],"bad_exchanges":losses(bad),
            "causes":[dict(kind=kind,theme=tag,**losses(ms)) for (kind,tag),ms in sorted(reasons.items(),key=lambda item:-len(item[1]))],
            "psych_matrix":[dict(motif=m,tag=t,count=n) for (m,t),n in matrix.most_common()],
            "streaks":[dict(name=k,n=len(v),win_rate=round(100*fmean(v),1) if v else None) for k,v in streaks.items()],
            "openings":[dict(name=k,games=sum(v.values()),results=v) for k,v in sorted(openings.items(),key=lambda item:-sum(item[1].values()))[:15]],
            **{k:buckets(v) for k,v in groups.items()}}
