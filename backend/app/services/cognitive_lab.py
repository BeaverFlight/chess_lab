"""Cognitive training: engine-grounded observations, not psychological diagnoses."""
import io
import json
from datetime import datetime, timezone
from uuid import uuid4

import chess
import chess.pgn
from app.config import settings
from app.db.database import db, library_db, rows, required
from app.engine.scheduler import engine_session, P1
from app.engine.eval_cache import cached, completed_depth, ReviewCache
from app.engine.position_features import PositionFeatureExtractor, AXES
from app.services.skill_graph import record_opportunity, recalculate

MODES = ("candidates", "calc_tree", "intuition_vs_calc", "eval_calibration")
CAUSES = ("not_found_candidate", "visualization_error", "incomplete_calc",
          "missed_opponent_reply", "eval_error", "choice_error", "insufficient_control")
LEVELS = ("losing", "worse", "equal", "better", "winning")
FACTORS = (*AXES, "material", "initiative")
SKILLS = {"not_found_candidate":"candidates", "visualization_error":"visualization",
          "incomplete_calc":"depth", "missed_opponent_reply":"opponent_replies",
          "eval_error":"leaf_evaluation", "insufficient_control":"opponent_replies"}

def now():
    return datetime.now(timezone.utc)

def dump(value):
    return json.dumps(value, ensure_ascii=False)

def level(cp):
    return 0 if cp < -200 else 1 if cp < -50 else 2 if cp <= 50 else 3 if cp <= 200 else 4

def valid_board(fen):
    board = chess.Board(fen)
    if not board.is_valid() or board.is_game_over():
        raise ValueError("Нужна корректная незавершённая позиция")
    return board

def move(board, uci):
    try:
        parsed=board.parse_uci(uci)
        if parsed not in board.legal_moves: raise ValueError('illegal')
        return parsed
    except (ValueError, TypeError):
        raise ValueError("Нелегальный ход: " + str(uci)) from None

def classify(board, root):
    if PositionFeatureExtractor().extract(board)["phase"] == "Эндшпиль":
        return "endgame"
    lines = root["top_lines"]
    if board.is_check() or (root["cp"] * (1 if board.turn else -1) < -100):
        return "defense"
    if lines and (board.is_capture(move(board, lines[0]["pv"][0])) or board.gives_check(move(board, lines[0]["pv"][0]))):
        return "tactics"
    return "positional"

def pool(source):
    cfg = settings()
    if source in ("auto","game"):
        for r in rows("""SELECT m.fen,m.game_id,m.ply FROM moves m JOIN reviews r USING(game_id,ply)
            JOIN games g ON g.id=m.game_id LEFT JOIN move_style_features s USING(game_id,ply)
            WHERE ?<>'' AND ((lower(g.white)=lower(?) AND m.side='white') OR (lower(g.black)=lower(?) AND m.side='black'))
            AND (coalesce(s.is_choice_point,0)=1 OR m.ply BETWEEN 16 AND 70)
            ORDER BY coalesce(s.is_choice_point,0) DESC, random() LIMIT 80""",(cfg.username,cfg.username,cfg.username)):
            yield r["fen"],"game",f'{r["game_id"]}:{r["ply"]}'
    if source in ("auto","master","puzzle"):
        with library_db() as conn:
            masters = conn.execute("SELECT id,pgn,stops_json FROM master_games ORDER BY random() LIMIT 20").fetchall() if source != "puzzle" else []
            puzzles = conn.execute("SELECT id,fen FROM lib_puzzles ORDER BY random() LIMIT 40").fetchall() if source != "master" else []
        for r in masters:
            game = chess.pgn.read_game(io.StringIO(r["pgn"]))
            if game:
                nodes=[game,*game.mainline()]
                for stop in json.loads(r["stops_json"]):
                    ply=stop["ply"]
                    if 0<=ply<len(nodes):
                        yield nodes[ply].board().fen(),"master",f'{r["id"]}:{ply}'
        for r in puzzles:
            yield r["fen"],"puzzle",f'lib:{r["id"]}'
    if source in ("auto","puzzle"):
        for r in rows("SELECT id,fen FROM puzzles ORDER BY random() LIMIT 40"):
            yield r["fen"],"puzzle",f'personal:{r["id"]}'

class Analyzer:
    def __init__(self, engine, depth):
        self.engine, self.depth = engine, depth
        self.local = ReviewCache()
    async def __call__(self, board, count=3):
        value = await cached(self.engine, board, self.depth, count, local=self.local, origin="ai")
        required_lines = 0 if board.is_game_over() else min(count, board.legal_moves.count())
        if completed_depth(value, required_lines) < self.depth:
            raise ValueError("Движок не завершил необходимую глубину анализа")
        return value

async def next_task(mode, source="auto", fen=None):
    if mode not in MODES or source not in ("auto","game","master","puzzle","custom"):
        raise ValueError("Неизвестный режим или источник")
    if source=="custom" and not fen:
        raise ValueError("Введите FEN")
    candidates = [(fen,"custom","")] if source=="custom" else list(pool(source))
    used = {r["fen"] for r in rows("SELECT fen FROM cognitive_sessions WHERE mode=? ORDER BY id DESC LIMIT 30",(mode,))}
    candidates.sort(key=lambda item: item[0] in used)
    cfg=settings()
    async with engine_session(cfg,P1) as engine:
        analyze=Analyzer(engine,cfg.quick_depth)
        for fen,kind,ref in candidates:
            try:
                board=valid_board(fen)
            except ValueError:
                continue
            if board.legal_moves.count() < (2 if mode=="candidates" else 1):
                continue
            root=await analyze(board,5 if mode=="candidates" else 3)
            root["cognitive_depth"]=cfg.quick_depth
            token=uuid4().hex
            position_type=classify(board,root)
            start=now().isoformat()
            with db() as conn:
                conn.execute("DELETE FROM cognitive_tasks WHERE session_id IS NULL AND julianday(started_at) < julianday('now','-2 days')")
                conn.execute("INSERT INTO cognitive_tasks(token,mode,fen,source_type,source_ref,position_type,started_at,root_json) VALUES(?,?,?,?,?,?,?,?)",
                             (token,mode,board.fen(),kind,ref,position_type,start,dump(root)))
            return dict(token=token,fen=board.fen(),source_type=kind,source_ref=ref,position_type=position_type,started_at=start,limit_sec={"candidates":60,"calc_tree":180,"intuition_vs_calc":7,"eval_calibration":90}[mode])
    raise ValueError("Нет подходящих позиций. Импортируйте партии или выберите другой источник.")

def confidence(value):
    if type(value) is not int or not 0<=value<=100:
        raise ValueError("Уверенность должна быть от 0 до 100")
    return value

def intuition(token, uci, conf):
    confidence(conf)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        task=conn.execute("SELECT * FROM cognitive_tasks WHERE token=?",(token,)).fetchone()
        if not task or task["mode"]!="intuition_vs_calc" or task["intuition_json"] or task["session_id"]:
            raise ValueError("Интуитивный этап уже завершён или отсутствует")
        move(valid_board(task["fen"]),uci)
        end=now()
        data=dict(move=uci,confidence=conf,finished_at=end.isoformat(),spent_sec=max(0,(end-datetime.fromisoformat(task["started_at"])).total_seconds()))
        conn.execute("UPDATE cognitive_tasks SET intuition_json=? WHERE token=?",(dump(data),token))
    return {"limit_sec":90}

def comparison(first, final):
    return ("both_good" if final else "overthinking_hurt") if first else ("improved_by_calc" if final else "both_bad")

async def diagnose(board, mode, payload, root, analyze):
    sign=1 if board.turn else -1
    causes=set()
    evidence=[]
    values={}
    def mark(code,path,**details):
        causes.add(code)
        evidence.append(dict(code=code,path=list(path),**details))
    async def loss_at(pos, uci, ev):
        m=move(pos,uci)
        local_sign=1 if pos.turn else -1
        for line in ev["top_lines"]:
            if line["pv"][0]==uci:
                return max(0,(ev["cp"]-line["cp"])*local_sign),line["cp"]*sign
        child=pos.copy(); child.push(m)
        result=await analyze(child,3)
        return max(0,(ev["cp"]-result["cp"])*local_sign),result["cp"]*sign
    best_moves=[x["pv"][0] for x in root["top_lines"] if (root["cp"]-x["cp"])*sign<=35]
    result={"root":root,"acceptable":best_moves}
    if mode=="candidates":
        entries=payload.get("candidates",[])
        if not 2<=len(entries)<=4 or len({e["move"] for e in entries})!=len(entries):
            raise ValueError("Укажите 2–4 различных кандидата")
        for entry in entries:
            uci=entry["move"]
            loss,_=await loss_at(board,uci,root)
            values[uci]=loss
        found=any(v<=35 for v in values.values())
        if not found: mark("not_found_candidate",[])
        strong=sum(v<=60 for v in values.values())
        diversity=len({board.piece_type_at(move(board,u).from_square) for u in values})
        threat=None
        if not board.is_check():
            null=board.copy();null.push(chess.Move.null())
            if not null.is_game_over() and null.is_valid():
                ev=await analyze(null,3)
                threat=max(0,(root["cp"]-ev["cp"])*sign)
        protected=threat is None or threat<=150 or strong>0
        if not protected: mark("missed_opponent_reply",[])
        times=[float(e.get("at_sec",0)) for e in entries]
        if any(not 0<=t<=86400 for t in times) or times!=sorted(times):
            raise ValueError("Некорректное время кандидатов")
        ideas={e.get("idea") for e in entries if e.get("idea") and values[e["move"]]<=60}
        timing_ok=times[0]<=40 and times[-1]-times[0]<=60
        score=40*found+35*strong/len(entries)+15*protected+5*min(1,max(diversity,len(ideas))/2)+5*timing_ok
        result.update(losses=values,strong_count=strong,pv1_found=root["pv"][0] in values,diversity=diversity,ideas=sorted(ideas),threat_cp=threat,defense_covered=protected,candidate_times=times,timing_ok=timing_ok)
        success=found and strong>=2 and protected
    elif mode=="intuition_vs_calc":
        first=payload["intuition"]["move"]; final=payload.get("final_move")
        if not final: raise ValueError("Выберите итоговый ход")
        a,_=await loss_at(board,first,root); b,_=await loss_at(board,final,root)
        result.update(intuition_loss=a,final_loss=b,verdict=comparison(a<=35,b<=35))
        score=max(0,100-b/3);success=b<=35
        if not success: mark("not_found_candidate",[])
    elif mode=="eval_calibration":
        if payload.get("evaluation") not in LEVELS: raise ValueError("Выберите оценку позиции")
        subjective=LEVELS.index(payload["evaluation"])
        actual=level(root["cp"]*sign)
        factors=payload.get("factors",[])
        if not 1<=len(set(factors))<=2 or len(factors)!=len(set(factors)) or not set(factors)<=set(FACTORS):
            raise ValueError("Выберите один или два фактора")
        features=PositionFeatureExtractor().extract(board)
        differences={k:features["white"]["scores"][k]-features["black"]["scores"][k] for k in AXES}
        differences["material"]=features["white"]["material_balance"]
        differences["initiative"]=features["white"]["initiative"]-features["black"]["initiative"]
        result.update(actual=LEVELS[actual],subjective=LEVELS[subjective],factor_differences=differences)
        if abs(actual-subjective)>=2: mark("eval_error",[])
        score=100-25*abs(actual-subjective);success=actual==subjective
    else:
        branches=payload.get("branches",[])
        if not 1<=len(branches)<=8: raise ValueError("Добавьте от одной до восьми веток")
        children={}; leaves={}; root_losses={}
        final=payload.get("final_move")
        if not final: raise ValueError("Выберите итоговый ход")
        move(board,final)
        for i,branch in enumerate(branches):
            path=tuple(branch["moves"])
            if not 1<=len(path)<=4 or (i==0 and len(path)<2) or path in leaves:
                raise ValueError("Главная ветка: 2–4 полухода; дополнительные: 1–4")
            pos=board.copy()
            for j,uci in enumerate(path):
                children.setdefault(path[:j],set()).add(uci)
                pos.push(move(pos,uci))
            leaves[path]=LEVELS.index(branch["evaluation"])
        if final not in children[()]: raise ValueError("Итоговый ход должен быть в дереве")
        if any(path in children for path in leaves): raise ValueError("Оцените только конечные листья")
        for uci in children[()]:
            root_losses[uci]=(await loss_at(board,uci,root))[0]
        good={u for u,v in root_losses.items() if v<=35}
        if not good: mark("not_found_candidate",[])
        if payload.get("illegal_attempts",0)>0: mark("visualization_error",[])
        correct_roots=set()
        strong_paths={():True}
        for path in sorted(set(children)|set(leaves),key=lambda p:(len(p),p)):
            pos=board.copy()
            for uci in path:pos.push(move(pos,uci))
            ev=root if not path else await analyze(pos,3)
            if path in children:
                for u in children[path]:
                    loss,_=await loss_at(pos,u,ev)
                    strong_paths[path+(u,)]=strong_paths.get(path,False) and loss<=60
            if path in children and pos.turn!=board.turn and ev["top_lines"]:
                replies=children[path]
                losses=[(await loss_at(pos,u,ev))[0] for u in replies]
                if min(losses)>=150:
                    mark("missed_opponent_reply",path,expected=sorted(replies),engine=ev["pv"][0],gap_cp=min(losses))
                    if path==(final,) and root_losses[final]>=150:mark("insufficient_control",path,engine=ev["pv"][0],gap_cp=min(losses))
            if path in leaves:
                actual=level(ev["cp"]*sign)
                if path[0] in good and strong_paths.get(path) and actual==leaves[path]:correct_roots.add(path[0])
                if path[0] in good and strong_paths.get(path) and abs(actual-leaves[path])>=2:
                    mark("eval_error",path,actual=LEVELS[actual],subjective=LEVELS[leaves[path]])
                if ev["pv"]:
                    best=move(pos,ev["pv"][0])
                    if pos.is_capture(best) or pos.gives_check(best):
                        # A null-move comparison measures the urgency of the forcing continuation.
                        swing=0
                        if not pos.is_check():
                            skipped=pos.copy();skipped.push(chess.Move.null())
                            if not skipped.is_game_over() and skipped.is_valid():
                                stand=await analyze(skipped,3)
                                swing=(ev["cp"]-stand["cp"])*(1 if pos.turn else -1)
                        elif len(ev["top_lines"])>1:
                            swing=(ev["cp"]-ev["top_lines"][-1]["cp"])*(1 if pos.turn else -1)
                        if swing>=150:
                            mark("incomplete_calc",path,engine=best.uci(),gap_cp=swing,cp=ev["cp"]*sign)
        if correct_roots and root_losses[final]>35:mark("choice_error",[],chosen=final,acceptable=sorted(correct_roots))
        child=board.copy();child.push(move(board,final))
        after=await analyze(child,3)
        if "insufficient_control" not in causes and after["pv"] and root_losses[final]>=150 and after["pv"][0] not in children.get((final,),set()):
            mark("insufficient_control",(final,),engine=after["pv"][0],gap_cp=root_losses[final])
        result.update(losses=root_losses,final_loss=root_losses[final],branches=branches,leaf_evaluation_observed=any(strong_paths.get(path) for path in leaves))
        score=max(0,100-15*len(causes)-min(40,root_losses[final]/5))
        success=root_losses[final]<=35 and not causes
    result.update(evidence=evidence,first_divergence=min((e for e in evidence if e.get("gap_cp",0)>=150),key=lambda e:len(e["path"]),default=None))
    return result,[c for c in CAUSES if c in causes],round(score,2),int(success)

def calibration(samples):
    bins=[]
    for lo,hi in ((0,20),(21,40),(41,60),(61,80),(81,100)):
        subset=[r for r in samples if lo<=r["confidence_pct"]<=hi]
        n=len(subset)
        bins.append(dict(label=f"{lo}–{hi}%",n=n,confidence=sum(r["confidence_pct"] for r in subset)/n if n else None,success=100*sum(r["is_success"] for r in subset)/n if n else None))
    n=len(samples)
    return dict(n=n,buckets=bins,brier=sum((r["confidence_pct"]/100-r["is_success"])**2 for r in samples)/n if n else None,
                ece=sum(b["n"]*abs(b["confidence"]-b["success"])/100 for b in bins if b["n"])/n if n else None)

async def finish(token, payload, conf):
    confidence(conf)
    task=required("SELECT * FROM cognitive_tasks WHERE token=?",(token,))
    if task["session_id"]:raise ValueError("Сессия уже завершена")
    if task["mode"]=="intuition_vs_calc":
        if not task["intuition_json"]:raise ValueError("Сначала завершите интуитивный этап")
        payload={**payload,"intuition":json.loads(task["intuition_json"])}
    end=now()
    cfg=settings()
    board=valid_board(task["fen"])
    root=json.loads(task["root_json"])
    async with engine_session(cfg,P1) as engine:
        evaluation,causes,score,success=await diagnose(board,task["mode"],payload,root,Analyzer(engine,root.get("cognitive_depth",cfg.quick_depth)))
    observed={"candidates":["candidates","opponent_replies"],"calc_tree":["candidates","visualization","opponent_replies","depth","leaf_evaluation"],"intuition_vs_calc":["candidates"],"eval_calibration":["leaf_evaluation"]}[task["mode"]]
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT session_id FROM cognitive_tasks WHERE token=?",(token,)).fetchone()[0]:raise ValueError("Сессия уже завершена")
        session=conn.execute("""INSERT INTO cognitive_sessions(mode,fen,source_type,source_ref,position_type,started_at,finished_at,spent_sec,confidence_pct,user_payload_json,engine_eval_json,root_causes_json,score,is_success)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(task["mode"],task["fen"],task["source_type"],task["source_ref"],task["position_type"],task["started_at"],end.isoformat(),max(0,(end-datetime.fromisoformat(task["started_at"])).total_seconds()),conf,dump(payload),dump(evaluation),dump(causes),score,success)).lastrowid
        conn.execute("UPDATE cognitive_tasks SET session_id=? WHERE token=?",(session,token))
        for skill in observed:
            failed=any(SKILLS.get(c)==skill for c in causes)
            if skill=="leaf_evaluation" and task["mode"]=="calc_tree" and not evaluation.get("leaf_evaluation_observed"):
                continue
            if skill=="leaf_evaluation" and task["mode"]=="eval_calibration":
                failed=not success
            if skill=="candidates" and task["mode"]=="intuition_vs_calc":
                failed=not success
            if skill=="opponent_replies" and task["mode"]=="candidates" and (evaluation.get("threat_cp") or 0)<=150:
                continue
            record_opportunity("calculation."+skill,"cognitive",str(session),task["fen"],int(not failed),connection=conn)
        recalculate(conn,True)
    return dict(id=session,score=score,is_success=success,root_causes=causes,engine=evaluation)

def analytics():
    samples=rows("SELECT * FROM cognitive_sessions ORDER BY id DESC")
    causes={code:{"count":0,"examples":[]} for code in CAUSES}
    verdicts={k:0 for k in ("both_good","both_bad","improved_by_calc","overthinking_hurt")}
    for row in samples:
        for code in json.loads(row["root_causes_json"]):
            item=causes[code];item["count"]+=1
            if len(item["examples"])<3:item["examples"].append(dict(id=row["id"],fen=row["fen"],mode=row["mode"]))
        verdict=json.loads(row["engine_eval_json"]).get("verdict")
        if verdict in verdicts:verdicts[verdict]+=1
    return dict(causes=causes,calibration=calibration(samples),by_type={k:calibration([r for r in samples if r["position_type"]==k]) for k in ("tactics","defense","positional","endgame","general")},intuition=verdicts)
