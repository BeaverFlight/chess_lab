"""Incremental local Chess DNA. No new engine searches during recomputation."""
import hashlib
import json
import math
from statistics import mean
from threading import Lock

import chess

from app.config import settings
from app.db.database import db, library_db
from app.engine.eval_cache import position_parts, completed_depth
from app.engine.position_features import PositionFeatureExtractor
from app.services import analytics, practical_chess, style_evolution
from app.services.move_preferences import AXES, MACROS, VERSION, analyze_choice, valid_lines, comparable, gap

LOCK=Lock()
EXTRACTOR=PositionFeatureExtractor()
LABELS=dict(attack="Атака",tactics="Тактические осложнения",positional="Позиционная игра",defense="Защита",endgame="Эндшпиль")
DISCLAIMER="Сравнивается геометрия стилевых предпочтений, а не сила, рейтинг или качество игры. Малая выборка мастера ненадёжна."
NOTE="Шкала показывает долю предпочтения одного полюса среди различимых альтернатив: 50 — баланс. Неразличимые варианты не входят в знаменатель. Пороги различимости эвристические."


def dump(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"))


def fingerprint(value):
    return hashlib.sha256(dump(value).encode()).hexdigest()


def confidence(n):
    return "low" if n<30 else "medium" if n<100 else "high"


def axis_summary(choices,key):
    usable=[x for x in choices if x.get(key) is not None]
    n=len(usable)
    values=[x[key] for x in usable]
    positive=sum(v>0 for v in values)
    negative=sum(v<0 for v in values)
    balanced=n-positive-negative
    score=round(50+50*mean(values),1) if n else None
    # Cluster by game to avoid treating consecutive correlated moves as independent.
    grouped={}
    for i,x in enumerate(usable):
        grouped.setdefault(x.get("game_id",i),[]).append(x[key])
    clusters=[mean(v) for v in grouped.values()]
    interval=None
    if len(clusters)>=2:
        center=mean(values)
        # Cluster sandwich standard error for the move-weighted mean.
        residuals=[sum(v-center for v in group) for group in grouped.values()]
        se=math.sqrt(len(clusters)/(len(clusters)-1)*sum(v*v for v in residuals))/n
        interval=[round(max(0,50+50*(center-1.96*se)),1),round(min(100,50+50*(center+1.96*se)),1)]
    evidence=sorted((x for x in usable if x.get("game_id") is not None and x.get("ply") is not None),
                    key=lambda x:(-abs(x[key]),x["game_id"],x["ply"]))
    examples=[]
    for direction in (1,-1):
        for x in [v for v in evidence if v[key]*direction>0][:2]:
            examples.append(dict(game_id=x["game_id"],ply=x["ply"],direction=direction,
                                 played=x["opportunity"].get("_played"),alternatives=x["opportunity"].get("_alternatives",[])))
    reliable=bool(n>=30 and len(clusters)>=10 and interval and (interval[0]>50 or interval[1]<50))
    level=confidence(n) if len(clusters)>=10 else "low"
    return dict(score=score,n=n,n_games=len(clusters),positive=positive,negative=negative,balanced=balanced,
                interval=interval,confidence=level,clear_direction=reliable,examples=examples)


def aggregate(choices):
    n=len(choices)
    stats={key:axis_summary(choices,key) for key in AXES}
    dimensions={key:v["score"] for key,v in stats.items()}
    pairs={}
    for key in MACROS:
        chosen=[x for x in choices if x["macro_type"]==key]
        # Compare only mixed menus: a category available alongside another.
        opportunities=[x for x in choices if 0<x["opportunity"].get(key,0)<1]
        count=len(opportunities)
        observed=sum(x["macro_type"]==key for x in opportunities)
        expected=sum(x["opportunity"][key] for x in opportunities)
        # Relative to the available headroom in each direction. 50 means
        # observed equals expected, 100 always chosen, 0 never chosen.
        diff=observed-expected
        denom=count-expected if diff>=0 else expected
        pref=round(50+50*diff/denom,1) if count and denom else None
        values=[x["move_effectiveness"] for x in chosen if x["move_effectiveness"] is not None]
        eff=round(mean(values),2) if values else None
        if key=="endgame":
            insight="Эндшпиль — стадия партии, не альтернатива атаке или защите. Здесь оценивается только качество решений."
        elif not count:
            insight="Не найдено ситуаций, в которых этот тип конкурировал с другим."
        else:
            insight=(f"Выбрано {observed} из {count} смешанных возможностей; при равномерном выборе ожидалось {expected:.1f}. "
                     + ("Выбор чаще ожидаемого." if diff>0 else "Выбор реже ожидаемого." if diff<0 else "Выбор соответствует доступности.")
                     + (" Точность низкая несмотря на предпочтение." if pref>=60 and eff is not None and eff<75 else ""))
        pairs[key]=dict(label_ru=LABELS[key],preference_score=pref,effectiveness_score=eff,
                        n_samples=len(chosen),n_opportunities=count,observed=observed,expected=round(expected,2),
                        confidence=confidence(count),insight_ru=insight)
    return dict(dimensions=dimensions,axis_stats=stats,preference_vs_eff=pairs,n_choice_points=n,confidence=confidence(n))

def similar(dimensions, masters, n, axis_stats=None):
    if n<30:
        return []
    result=[]
    for m in masters:
        try:
            data=json.loads(m["dimensions_json"])
            if data.get("version")!=VERSION or m["n_choice_points"]<30 or m["n_games"]<2:
                continue
            values=data["dimensions"]
            common=[k for k in AXES if dimensions[k] is not None and values.get(k) is not None
                    and data["axis_n"].get(k,0)>=30 and (not axis_stats or axis_stats[k]["n"]>=30)]
            if len(common)<4:
                continue
            a=[dimensions[k]-50 for k in common]
            b=[values[k]-50 for k in common]
            an=math.sqrt(sum(v*v for v in a))
            bn=math.sqrt(sum(v*v for v in b))
            if not an or not bn:
                continue
            similarity=max(-1,min(1,sum(x*y for x,y in zip(a,b))/(an*bn)))
            result.append(dict(master_name=m["master_name"],label_ru=m["label_ru"],n_games=m["n_games"],
                               n_choice_points=m["n_choice_points"],similarity=round(similarity,4),
                               description=m["description"],confidence=confidence(m["n_choice_points"]),common_axes=len(common),dimensions={k:values[k] for k in common},style_only_disclaimer=True))
        except (KeyError,TypeError,ValueError):
            continue
    return sorted(result,key=lambda x:x["similarity"],reverse=True)


def side_for(game,username):
    return next((side for side in ("white","black") if game[side].casefold()==username.casefold()),None) if username else None


def selected(conn,username,selection=None):
    return analytics.selected_games(conn,username,**(selection or {})) if username else []


def stored_lines(conn,board,review,refinements):
    lines=json.loads(review["top_lines"] or "[]")
    stability=json.loads(review["stability_json"] or "{}")
    # Refined results preserve exact position provenance; do not change saved move grades.
    depth=max((line.get("depth",0) for line in lines),default=0)
    options=[(len(valid_lines(board,lines)),depth,lines,stability)]
    candidates=list(refinements)
    key=position_parts(board)[0]
    for row in conn.execute("SELECT value FROM eval_cache_v2 WHERE position_key=? AND multipv>=2 ORDER BY multipv DESC,depth DESC LIMIT 12",(key,)):
        candidates.append(row[0])
    for raw in candidates:
        try:
            value=json.loads(raw)
            top=value.get("top_lines",[])
            d=completed_depth(value,min(2,board.legal_moves.count()))
            # Don't combine ranks from different searches. Prefer broad, completed coverage.
            if d and d>=depth and value.get("mate")==review["mate_before"] and (value.get("cp") is not None):
                if abs(value["cp"]-review["cp_before"])<=100:
                    options.append((len(valid_lines(board,top)),d,top,value.get("stability",{})))
        except (ValueError,TypeError,KeyError):
            continue
    _,_,lines,stability=max(options,key=lambda x:x[:2])
    return lines,stability


def load_game(conn,game):
    moves=[dict(r) for r in conn.execute("SELECT * FROM moves WHERE game_id=? ORDER BY ply",(game["id"],))]
    reviews={r["ply"]:dict(r) for r in conn.execute("SELECT * FROM reviews WHERE game_id=?",(game["id"],))}
    refinements={}
    for r in conn.execute("SELECT ply,result_json FROM refinement_queue WHERE game_id=? AND status='done' AND result_json IS NOT NULL",(game["id"],)):
        refinements.setdefault(r["ply"],[]).append(r["result_json"])
    board=chess.Board(game["start_fen"])
    for m in moves:
        r=reviews.get(m["ply"])
        m["review"]=r
        if r and r["cp_before"] is not None:
            m["lines"],m["stability"]=stored_lines(conn,board,r,refinements.get(m["ply"],[]))
        else:
            m["lines"],m["stability"]=[],{}
        board.push_uci(m["uci"])
    return moves


def calculate(game,moves,side):
    board=chess.Board(game["start_fen"])
    choices=[]; positions=[]
    previous=None
    for m in moves:
        r=m["review"]; raw=m["lines"]; stability=m["stability"]
        played=board.parse_uci(m["uci"])
        choice=None
        lines=valid_lines(board,raw)
        if any(x.get("mate") is not None for x in raw):
            lines=[]
        vol=stability.get("score_volatility")
        initiative=threats=None
        if r and r["cp_before"] is not None:
            features=EXTRACTOR.extract(board)
            enemy="black" if side=="white" else "white"
            initiative=features[side]["initiative"]-features[enemy]["initiative"]
            threats=features["white"]["initiative"]+features["black"]["initiative"]
            if m["side"]==side:
                choice=analyze_choice(board,m["ply"],played,r["cp_before"],r["mate_before"],raw,
                                      r["strict_accuracy"],json.loads(r["refutation_pv"] or "[]"),vol,previous)
        if m["side"]==side and r:
            choices.append(dict(game_id=game["id"],ply=m["ply"],side=side,
                                **(choice or dict(is_choice_point=0,alt_count=len(comparable(board,lines)),opportunity={}))))
        positions.append({**m,"gap":gap(board,lines),"viable":len(comparable(board,lines)),
                          "complexity":practical_chess.complexity_index(board,raw,vol,threats),
                          "initiative":initiative})
        board.push(played)
        previous=played
    practical=practical_chess.collect(game,side,positions) if moves and all(m["review"] is not None and m["review"]["cp_before"] is not None and m["review"]["cp"] is not None for m in moves) else None
    return choices,practical


def recompute(username=None):
    username=settings().username if username is None else username
    if not username:
        raise ValueError("Укажите игровой ник в настройках")
    count=skipped=0
    with LOCK:
        with db() as conn:
            games=selected(conn,username,dict(rated_only=False,min_moves=1))
        for g in games:
            side=side_for(g,username)
            if not side:
                continue
            with db() as conn:
                moves=load_game(conn,g)
                stamp=fingerprint([VERSION,EXTRACTOR.feature_version,username.casefold(),g,moves])
                old=conn.execute("SELECT fingerprint FROM dna_source_state WHERE game_id=?",(g["id"],)).fetchone()
                if old and old[0]==stamp:
                    skipped+=1
                    continue
            choices,practical=calculate(g,moves,side)
            with db() as conn:
                conn.execute("DELETE FROM move_style_features WHERE game_id=?",(g["id"],))
                conn.execute("DELETE FROM practical_game_metrics WHERE game_id=?",(g["id"],))
                for choice in choices:
                    row={k:choice.get(k) for k in ("game_id","ply","side","is_choice_point","alt_count",*AXES,"macro_type","move_effectiveness")}
                    row["opportunity_json"]=dump(choice["opportunity"])
                    cols=",".join(row)
                    conn.execute(f"INSERT INTO move_style_features({cols}) VALUES({','.join(':'+k for k in row)})",row)
                if practical:
                    practical["details_json"]=dump(practical.pop("details"))
                    row=dict(game_id=g["id"],**practical)
                    conn.execute(f"INSERT INTO practical_game_metrics({','.join(row)}) VALUES({','.join(':'+k for k in row)})",row)
                conn.execute("INSERT OR REPLACE INTO dna_source_state(game_id,fingerprint,username) VALUES(?,?,?)",(g["id"],stamp,username.casefold()))
            count+=1
        result=profile(username,save=True)
        profile(username,window="25",save=True)
    return dict(recomputed=count,skipped=skipped,n_choice_points=result["n_choice_points"],n_games=result["n_games"])


def read_selection(username,selection):
    with db() as conn:
        games=selected(conn,username,selection)
        ids={g["id"] for g in games}
        choices=[]
        records=[]
        for r in conn.execute("SELECT f.* FROM move_style_features f JOIN dna_source_state s USING(game_id) WHERE s.username=? AND f.is_choice_point=1",(username.casefold(),)):
            if r["game_id"] in ids:
                row=dict(r)
                row["opportunity"]=json.loads(row.pop("opportunity_json"))
                if row["opportunity"].get("_version")==VERSION:
                    choices.append(row)
        for r in conn.execute("SELECT p.* FROM practical_game_metrics p JOIN dna_source_state s USING(game_id) WHERE s.username=?",(username.casefold(),)):
            if r["game_id"] in ids:
                records.append(dict(r))
        processed={r[0] for r in conn.execute("SELECT game_id FROM dna_source_state WHERE username=?",(username.casefold(),))}
    return games,choices,records,processed


def profile(username=None,window="month",save=False,**selection):
    username=settings().username if username is None else username
    selection={"rated_only":True,**selection}
    games,choices,_,processed=read_selection(username,selection)
    result=aggregate(choices)
    with db() as conn:
        stale=conn.execute("SELECT count(*) FROM move_style_features f JOIN dna_source_state s USING(game_id) WHERE s.username=? AND f.is_choice_point=1 AND coalesce(json_extract(f.opportunity_json,'$._version'),0)<>?",(username.casefold(),VERSION)).fetchone()[0]
    with library_db() as conn:
        masters=[dict(r) for r in conn.execute("SELECT * FROM master_style_baselines")]
    sims=similar(result["dimensions"],masters,result["n_choice_points"],result["axis_stats"])
    evolution=[]
    for label,group in style_evolution.groups(games,window):
        ids={g["id"] for g in group}
        a=aggregate([r for r in choices if r["game_id"] in ids])
        evolution.append(dict(period_key=label,n_games=len(ids),**a))
    result.update(n_games=len({r["game_id"] for r in choices}),selected_games=len(games),
                  processed_games=sum(g["id"] in processed for g in games),evolution=evolution,master_similarity=sims,
                  master_baseline_count=sum(json.loads(m["dimensions_json"]).get("version")==VERSION for m in masters),needs_recompute=bool(stale),method_version=VERSION,style_only_disclaimer=True,disclaimer_ru=DISCLAIMER,note_ru=NOTE,
                  needs_username=not bool(username))
    if save:
        filter_hash=fingerprint([VERSION,username.casefold(),selection,window])
        with db() as conn:
            conn.execute("DELETE FROM style_snapshots WHERE filter_hash=?",(filter_hash,))
            for item in [dict(result,period_key="all"),*evolution]:
                conn.execute("INSERT INTO style_snapshots(period_key,filter_hash,n_games,n_choice_points,dimensions_json,preference_vs_eff_json,master_similarity_json) VALUES(?,?,?,?,?,?,?)",
                             (item["period_key"],filter_hash,item["n_games"],item["n_choice_points"],dump(item["dimensions"]),dump(item["preference_vs_eff"]),dump(sims if item["period_key"]=="all" else similar(item["dimensions"],masters,item["n_choice_points"],item["axis_stats"]))))
    return result


def practical_profile(username=None,**selection):
    username=settings().username if username is None else username
    games,_,records,_=read_selection(username,{"rated_only":True,**selection})
    return dict(**practical_chess.aggregate(records),selected_games=len(games),needs_username=not bool(username))
