"""Practical proxies from saved reviews. Null means no observed opportunity."""
import math
from statistics import mean

from app.engine.evaluator import win_percent
from app.services.move_preferences import valid_lines, comparable, gap


def norm_factor(user_elo, opp_elo, category):
    # Conservative bounded adjustment; not a calibrated Elo prediction model.
    rating = max(.5,min(1.5, 1+(opp_elo-user_elo)/800)) if user_elo and opp_elo else 1.
    time = {"Пуля":.65,"Блиц":.85,"Рапид":1.,"Классика":1.15,"bullet":.65,"blitz":.85,"rapid":1.,"daily":1.1,"classical":1.15}.get(category,1.)
    return rating*time


def ratio(n,d):
    return round(100*n/d,2) if d else None


def complexity_index(board, raw_lines, volatility=None, threats=None):
    lines = valid_lines(board,raw_lines)
    if len(lines)<2 or any(x.get("mate") is not None for x in raw_lines):
        return None
    # More plausible options, a narrow margin for error, threats and instability.
    components = [(min(5,len(comparable(board,lines)))-1)*25,
                  min(100,gap(board,lines)*100/180)]
    if threats is not None:
        components.append(min(100,threats*10))
    if volatility is not None:
        components.append(min(100,volatility))
    return round(mean(components),2)


def comeback_flags(sequence):
    losing=winning=recovered=spoiled=False
    for cp in sequence:
        if cp is None:
            continue
        pct=win_percent(cp)
        if losing and pct>=45:
            recovered=True
        if winning and pct<65:
            spoiled=True
        losing |= pct<=20
        winning |= pct>=80
    return int(losing),int(recovered),int(winning),int(winning and not spoiled)


def collect(game, side, positions):
    """positions contain consecutive reviewed plies, all cp in White POV."""
    sign=1 if side=="white" else -1
    factor=norm_factor(game[side+"_elo"],game[("black" if side=="white" else "white")+"_elo"],game["category"])
    count=critical=errors=opps=forced=streak=max_streak=initiative=retained=0
    complexities=[]; defense=[]; buckets={"-150..-249":[],"-250..-349":[],"-350..-450":[]}
    examples=[]; scores=[]
    prev=None; comparisons=0
    for p in positions:
        r=p["review"]
        if r is None or r["cp_before"] is None or r["cp"] is None:
            prev=None; streak=0
            continue
        before,after=sign*r["cp_before"],sign*r["cp"]
        scores.extend([before,after])
        if p["side"]==side:
            count+=1
            if p["complexity"] is not None:
                complexities.append(p["complexity"])
            if -450<=before<=-150 and r["mate_before"] is None:
                acc=r["strict_accuracy"]
                defense.append(acc)
                buckets["-150..-249" if before>=-249 else "-250..-349" if before>=-349 else "-350..-450"].append(acc)
            # Initiative retention: geometric advantage in threat activity on consecutive own turns.
            if prev is not None and prev["side"]!=side and prev["initiative"] is not None and prev["initiative"]>0 and p["initiative"] is not None:
                initiative+=1
                retained+=int(p["initiative"]>0)
            if p["initiative"] is not None and p["initiative"]>0:
                streak+=1; max_streak=max(max_streak,streak)
            else:
                streak=0
        elif prev is not None and prev["side"]==side and prev["ply"]+1==p["ply"] and p["gap"] is not None and prev["gap"] is not None:
            # Exclude already-decided positions and inherited critical gaps.
            created=p["gap"]>=120 and prev["gap"]<120
            threat_growth=p["initiative"] is not None and prev["initiative"] is not None and p["initiative"]>max(0,prev["initiative"])
            pressure=created or (threat_growth and (p["gap"]>=60 or (p["complexity"] or 0)>=50))
            if abs(before)<=400 and r["mate_before"] is None:
                comparisons+=1
                critical+=int(created)
                if pressure:
                    opps+=1
                    errors+=int(r["loss"]>=20)
                    forced+=int(p["viable"]==1)
                    examples.append(dict(game_id=game["id"],ply=p["ply"],fen=p["fen"],san=prev["san"],gap=p["gap"],complexity=p["complexity"],opponent_error=r["loss"]>=20))
        prev=p
    losing,recovered,winning,clean=comeback_flags(scores)
    # A clean winning trajectory is not a successful conversion if the result was not a win.
    clean=int(clean and game["result"]==("1-0" if side=="white" else "0-1"))
    return dict(created_critical_count=critical,user_move_count=count,opp_blunders_after_pressure=errors,
                pressure_opportunities=opps,forced_response_rate=ratio(forced,opps),initiative_streak_max=max_streak,
                defensive_resistance_acc=mean(defense) if defense else None,defensive_moves_count=len(defense),
                was_losing=losing,comeback_achieved=recovered,was_winning=winning,conversion_clean=clean,
                avg_position_complexity=mean(complexities) if complexities else None,opp_elo_norm_factor=factor,
                details=dict(comparisons=comparisons,forced=forced,initiative=initiative,retained=retained,
                             complexity_n=len(complexities),buckets={k:dict(n=len(v),sum=sum(v)) for k,v in buckets.items()},examples=examples))


def aggregate(records):
    import json
    details=[json.loads(r["details_json"]) for r in records]
    def normalized(num,den):
        d=sum(den(r,x) for r,x in zip(records,details))
        n=sum(num(r,x)*r["opp_elo_norm_factor"] for r,x in zip(records,details))
        return min(100,ratio(n,d)) if d else None
    metrics={
        "created_critical_rate":normalized(lambda r,x:r["created_critical_count"],lambda r,x:x["comparisons"]),
        "opponent_error_rate_norm":normalized(lambda r,x:r["opp_blunders_after_pressure"],lambda r,x:r["pressure_opportunities"]),
        "initiative_retention":normalized(lambda r,x:x["retained"],lambda r,x:x["initiative"]),
        "forced_response_rate":normalized(lambda r,x:x["forced"],lambda r,x:r["pressure_opportunities"]),
        "defensive_resistance":normalized(lambda r,x:(r["defensive_resistance_acc"] or 0)*r["defensive_moves_count"]/100,lambda r,x:r["defensive_moves_count"]),
        "comeback_rate":normalized(lambda r,x:r["comeback_achieved"],lambda r,x:r["was_losing"]),
        "conversion_reliability":normalized(lambda r,x:r["conversion_clean"],lambda r,x:r["was_winning"]),
    }
    buckets=[]
    for key in ("-150..-249","-250..-349","-350..-450"):
        n=sum(x["buckets"][key]["n"] for x in details)
        buckets.append(dict(range=key,n=n,accuracy=round(sum(x["buckets"][key]["sum"] for x in details)/n,2) if n else None))
    n=sum(x["complexity_n"] for x in details)
    examples=sorted((e for x in details for e in x["examples"]),key=lambda e:(e["gap"],e["complexity"] or 0),reverse=True)[:12]
    return dict(n_games=len(records),metrics=metrics,complexity_index=round(sum((r["avg_position_complexity"] or 0)*x["complexity_n"] for r,x in zip(records,details))/n,2) if n else None,
                complexity_n=n,resistance_profile=buckets,examples=examples,
                sample_sizes=dict(created_critical_rate=sum(x["comparisons"] for x in details),opponent_error_rate_norm=sum(r["pressure_opportunities"] for r in records),
                  initiative_retention=sum(x["initiative"] for x in details),forced_response_rate=sum(r["pressure_opportunities"] for r in records),
                  defensive_resistance=sum(r["defensive_moves_count"] for r in records),comeback_rate=sum(r["was_losing"] for r in records),
                  conversion_reliability=sum(r["was_winning"] for r in records)),
                normalization_note="Эвристическая поправка за рейтинг и контроль, не калиброванная вероятность; при неизвестном рейтинге множитель рейтинга равен 1.")
