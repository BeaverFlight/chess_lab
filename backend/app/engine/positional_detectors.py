"""Conservative review-only positional detectors: never launch an engine."""
import json

import chess

from app.engine.motif_detector import see
from app.engine.position_features import PositionFeatureExtractor, NOTE, side_name

TITLES = {
    "passive_bishop_locked": "Слон заперт своими пешками",
    "good_bishop_traded": "Размен активного слона на пассивную фигуру",
    "knight_on_rim_passive": "Конь на краю потерял активность",
    "missed_outpost": "Упущен форпост коня",
    "missed_open_file": "Упущена открытая линия ладьи",
    "king_shield_weakened": "Ослаблено прикрытие короля",
    "structural_damage": "Ухудшена пешечная структура",
    "center_surrendered": "Утрачен контроль центра",
    "piece_left_uncoordinated": "Нарушена координация фигур",
    "missed_quiet_improvement": "Упущено тихое улучшение фигуры",
}


def _json(value):
    return json.loads(value) if isinstance(value,str) else value or []


def _quiet(board, threshold=100):
    return not board.is_check() and not board.is_game_over() and not any(
        see(board,m)>=threshold for m in board.generate_legal_captures()
    )


def _line(board, sequence):
    sim=board.copy(stack=False)
    positions=[]
    for uci in sequence[:5]:
        try:
            move=sim.parse_uci(uci)
        except (ValueError,TypeError):
            break
        if not move:
            break
        sim.push(move)
        positions.append(sim.copy(stack=False))
    return positions


def _piece(features, square):
    return features["pieces"].get(chess.square_name(square), {})


def _count(features, key):
    return sum(bool(p.get(key)) for p in features["pieces"].values())


def _defects(features):
    pawns=features["pawn_structure"]
    return set(pawns["isolated"]+pawns["doubled"]+pawns["backward"])


class PositionalDetector:
    is_heuristic=True
    registry={}

    @classmethod
    def register(cls, key):
        def decorator(fn):
            cls.registry[key]=fn
            return fn
        return decorator

    def detect(self, board, played, review):
        """Return only evidence supported by both legal, saved quiet continuations."""
        if isinstance(played,str):
            played=board.parse_uci(played)
        if played not in board.legal_moves:
            return []
        cp, after=review.get("cp_before"),review.get("cp")
        loss=review.get("cpl_loss") or 0
        if cp is None or after is None or abs(cp)>500 or review.get("mate_before") is not None or review.get("mate") is not None:
            return []
        if loss<20 or loss>200 or review.get("best")==played.uci() or not _quiet(board,200):
            return []
        # Existing tactical attribution is stronger than a positional conjecture.
        tactical=("Вилка","Связка","Висящая","Мат","Вскрытое","Угроза","Зевок")
        if any(any(t.casefold() in tag.casefold() for t in tactical) for tag in _json(review.get("allowed_motifs"))+_json(review.get("missed_motifs"))):
            return []
        if board.is_capture(played) and see(board,played)<-100:
            return []
        best_pv=_json(review.get("pv"))
        if not best_pv or best_pv[0]!=review.get("best"):
            return []
        try:
            best=board.parse_uci(best_pv[0])
        except ValueError:
            return []
        if board.is_capture(best) and see(board,best)<0:
            return []
        actual_line=_line(board,[played.uci()]+_json(review.get("refutation_pv")))
        best_line=_line(board,best_pv)
        # Same horizon on both branches; do not infer a positional error from
        # an incomplete PV or from the middle of an exchange.
        leaves=next(((actual_line[i],best_line[i],i+1) for i in range(min(4,len(actual_line)-1,len(best_line)-1),1,-1)
                     if _quiet(actual_line[i]) and _quiet(best_line[i])),None)
        if leaves is None:
            return []
        extractor=PositionFeatureExtractor()
        color=board.turn
        side=side_name(color)
        enemy=side_name(not color)
        before=extractor.extract(board)
        immediate=extractor.extract(actual_line[0])
        alt_immediate=extractor.extract(best_line[0])
        a,b=(extractor.extract(x) for x in leaves[:2])
        f0,f1,f2,fa,fb=(x[side] for x in (before,immediate,alt_immediate,a,b))
        if abs(fa["material_balance"]-fb["material_balance"])>=200:
            return []
        # An evaluation drop is measured from the mover's point of view.
        eval_diff=(cp-after)*(1 if color else -1)
        if eval_diff<20:
            return []
        ctx=dict(board=board,played=played,best=best,old=f0,actual=f1,alt=f2,leaf=fa,alt_leaf=fb,
                 enemy=before[enemy],phase=before["phase"],phase_weight=before["phase_weight"])
        findings=[]
        for key,fn in self.registry.items():
            match=fn(ctx)
            if match is None:
                continue
            axis,squares,explanation=match
            delta=round(fa["scores"][axis]-f0["scores"][axis],2)
            gap=round(fb["scores"][axis]-fa["scores"][axis],2)
            if gap<4:
                continue
            squares=sorted(set(squares))
            findings.append(dict(detector_id=key,title=TITLES[key],affected_squares=squares,
                affected_pieces=[dict(square=s,piece=board.piece_at(chess.parse_square(s)).symbol()) for s in squares if board.piece_at(chess.parse_square(s))],
                feature_delta=dict(axis=axis,delta=delta,alternative_gap=gap,before=f0["scores"][axis],actual=fa["scores"][axis],alternative=fb["scores"][axis]),
                severity=round(min(100,loss/2+gap/2),2),alt_move_uci=best.uci(),alt_move_san=board.san(best),
                eval_diff_cp=eval_diff,explanation=explanation,is_heuristic=True,note=NOTE,leaf_plies=leaves[2]))
        return findings


register=PositionalDetector.register


@register("passive_bishop_locked")
def locked(c):
    if c["board"].piece_type_at(c["played"].from_square)!=chess.PAWN:
        return
    for s,p in c["old"]["pieces"].items():
        q=c["actual"]["pieces"].get(s,{})
        if p["piece"]=="B" and q.get("bad") and p["safe_mobility"]-q["safe_mobility"]>=2 and q["bad_index"]>=p["bad_index"]:
            return "bishop_quality",[s,chess.square_name(c["played"].to_square)],"Пешечный ход ограничил диагонали слона; в сохранённой альтернативе активность выше."


@register("good_bishop_traded")
def traded(c):
    board,move=c["board"],c["played"]
    old=_piece(c["old"],move.from_square)
    victim=_piece(c["enemy"],move.to_square)
    if old.get("good") and victim.get("safe_mobility",99)<=3 and victim.get("piece") in ("B","N") and sum(p["piece"]=="B" for p in c["leaf"]["pieces"].values())<sum(p["piece"]=="B" for p in c["old"]["pieces"].values()):
        return "bishop_quality",[old["square"],victim["square"]],"Активный слон исчез после размена с малоподвижной лёгкой фигурой."


@register("knight_on_rim_passive")
def rim(c):
    p,q=_piece(c["old"],c["played"].from_square),_piece(c["actual"],c["played"].to_square)
    if p.get("piece")=="N" and q.get("rim") and not p.get("rim") and p["safe_mobility"]-q["safe_mobility"]>=2:
        return "knight_quality",[p["square"],q["square"]],"На краю доски у коня стало меньше безопасных ходов."


@register("missed_outpost")
def outpost(c):
    p=_piece(c["alt"],c["best"].to_square)
    if p.get("outpost") and _count(c["alt_leaf"],"outpost")>_count(c["leaf"],"outpost"):
        return "knight_quality",[p["square"],chess.square_name(c["best"].from_square)],"Альтернативный ход закрепляет коня на защищённом форпосте."


@register("missed_open_file")
def open_file(c):
    p=_piece(c["alt"],c["best"].to_square)
    if p.get("open_file") and _count(c["alt_leaf"],"open_file")>_count(c["leaf"],"open_file"):
        return "rook_quality",[p["square"],chess.square_name(c["best"].from_square)],"Альтернатива занимает открытую вертикаль ладьёй."


@register("king_shield_weakened")
def shield(c):
    a,b=c["old"]["king"],c["actual"]["king"]
    if c["phase_weight"]>8 and a["square"]==b["square"] and len(a["shield"])>len(b["shield"]) and c["leaf"]["scores"]["king_safety"]<c["old"]["scores"]["king_safety"]:
        return "king_safety",list(set(a["shield"])-set(b["shield"]))+[a["square"]],"У короля стало меньше пешек прикрытия без достаточной компенсации в сохранённой линии."


@register("structural_damage")
def structure(c):
    added=_defects(c["actual"])-_defects(c["old"])
    if added and c["leaf"]["scores"]["pawn_structure"]<c["old"]["scores"]["pawn_structure"] and c["leaf"]["scores"]["activity"]<=c["alt_leaf"]["scores"]["activity"]+8:
        return "pawn_structure",list(added),"Появились новые слабые пешки, а активность не компенсирует ухудшение относительно альтернативы."


@register("center_surrendered")
def center(c):
    if c["old"]["scores"]["center_control"]-c["actual"]["scores"]["center_control"]>=12 and c["leaf"]["scores"]["center_control"]<c["old"]["scores"]["center_control"] and c["leaf"]["initiative"]<=c["alt_leaf"]["initiative"]:
        return "center_control",["d4","e4","d5","e5"],"Контроль центральных полей уменьшился без заметного прироста инициативы."


@register("piece_left_uncoordinated")
def coordination(c):
    lost=set(c["actual"]["coordination"]["hanging"])-set(c["old"]["coordination"]["hanging"])
    if lost and c["old"]["scores"]["coordination"]-c["actual"]["scores"]["coordination"]>=8:
        return "coordination",list(lost),"После хода появились атакованные фигуры без взаимной защиты."


@register("missed_quiet_improvement")
def improvement(c):
    board,move=c["board"],c["best"]
    if board.is_capture(move) or board.gives_check(move):
        return
    p,q=_piece(c["old"],move.from_square),_piece(c["alt"],move.to_square)
    if p and q and p["safe_mobility"]==min(x["safe_mobility"] for x in c["old"]["pieces"].values()) and q["safe_mobility"]-p["safe_mobility"]>=3:
        return "activity",[p["square"],q["square"]],"Тихая альтернатива улучшает одну из наименее активных фигур."
