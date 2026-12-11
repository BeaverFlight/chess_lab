"""Relative, mover-oriented style descriptors, not engine evaluation components."""
from collections import Counter

import chess

from app.engine.position_features import PositionFeatureExtractor, side_name
from app.engine.motif_detector import PIECE_VALUES

AXES = ("tactical_vs_positional", "risk_vs_cautious", "initiative_vs_reactive", "open_vs_closed", "complicating_vs_simplifying", "attack_vs_defense", "dynamic_vs_static", "initiative_vs_material", "flank_vs_central", "maneuver_vs_direct")
MACROS = ("attack", "tactics", "positional", "defense", "endgame")
VERSION = 2
EXTRACTOR = PositionFeatureExtractor()


def clamp(value):
    return max(-1., min(1., value))


def valid_lines(board, lines):
    """Only legal, distinct, scored lines from a single iteration."""
    result = {}
    depths={line.get("depth") for line in lines or [] if isinstance(line,dict) and line.get("depth") is not None}
    if len(depths)>1:
        return []
    for line in lines or []:
        if not isinstance(line, dict) or line.get("cp") is None or line.get("mate") is not None:
            continue
        pv = line.get("pv") or line.get("pv_uci") or []
        if not pv:
            continue
        try:
            replay = board.copy(stack=False)
            for token in pv[:4]:
                replay.push(replay.parse_uci(token))
        except (ValueError, TypeError):
            continue
        result.setdefault(pv[0], {**line, "pv": pv})
    sign = 1 if board.turn else -1
    return sorted(result.values(), key=lambda item: sign * item["cp"], reverse=True)


def gap(board, lines):
    return abs(lines[0]["cp"] - lines[1]["cp"]) if len(lines) >= 2 else None


def comparable(board, lines):
    if not lines:
        return []
    return [line for line in lines if abs(line["cp"] - lines[0]["cp"]) <= 60]


def is_choice_point(board, ply, cp_before, mate_before, lines, played=None, previous=None):
    if ply < 14 or cp_before is None or abs(cp_before) > 400 or mate_before is not None:
        return False
    if any(isinstance(x,dict) and x.get("mate") is not None for x in lines or []):
        return False
    lines=valid_lines(board,lines)
    if len(lines) < 2 or abs(lines[0]["cp"])>400 or gap(board, lines) > 55 or board.legal_moves.count() < 2:
        return False
    # A unique viable immediate recapture is not an expression of style.
    if played and previous and played.to_square == previous.to_square and board.is_capture(played):
        recaptures = [m for m in board.generate_legal_captures(to_mask=chess.BB_SQUARES[played.to_square])]
        # With history, distinguish a recapture from simply attacking the last
        # moved piece. The only immediate recapture is deliberately excluded.
        if board.move_stack and board.peek()==previous:
            prior=board.copy()
            prior.pop()
            if prior.is_capture(previous) and len(recaptures)==1:
                return False
    return True


def openness(board):
    central_pawns = sum(len(board.pieces(chess.PAWN, c) & chess.SquareSet(
        chess.BB_FILE_D | chess.BB_FILE_E)) for c in chess.COLORS)
    pawns = board.pieces(chess.PAWN, True) | board.pieces(chess.PAWN, False)
    open_files = sum(not (pawns & chess.SquareSet(mask)) for mask in chess.BB_FILES)
    return (4-central_pawns)/4 + open_files/8


def line_vector(board, pv, initial, volatility=None):
    side = side_name(board.turn)
    enemy = side_name(not board.turn)
    replay = board.copy(stack=False)
    own = forcing = flank = quiet = pawn_attack = 0
    for token in pv[:4]:
        move = replay.parse_uci(token)
        if replay.turn == board.turn:
            own += 1
            capture = replay.is_capture(move)
            check = replay.gives_check(move)
            piece = replay.piece_type_at(move.from_square)
            file = chess.square_file(move.to_square)
            flank += file in (0,1,2,5,6,7)
            quiet += not capture and not check and piece in (chess.KNIGHT,chess.BISHOP,chess.ROOK,chess.QUEEN)
            king = replay.king(not board.turn)
            pawn_attack += piece == chess.PAWN and king is not None and abs(file-chess.square_file(king)) <= 1
            forcing += capture or check
            if not capture and not check:
                # A newly attacked hanging/higher-value piece is a direct threat.
                before_attacks=set(replay.attacks(move.from_square))
                replay.push(move)
                targets=set(replay.attacks(move.to_square))-before_attacks
                threats=any(replay.color_at(s)==(not board.turn) and replay.piece_type_at(s)!=chess.KING and
                            (not replay.is_attacked_by(not board.turn,s) or
                             PIECE_VALUES.get(replay.piece_type_at(s),0)>PIECE_VALUES.get(piece,0))
                            for s in targets)
                replay.pop()
                if threats:
                    forcing+=1
                    quiet-=int(piece in (chess.KNIGHT,chess.BISHOP,chess.ROOK,chess.QUEEN))
        replay.push(move)
    end = EXTRACTOR.extract(replay)
    a,b = initial[side],end[side]
    x,y = initial[enemy],end[enemy]
    delta = lambda k: (b["scores"][k]-a["scores"][k])/100
    threat = (b["initiative"]-a["initiative"])/8
    suppress = (x["scores"]["activity"]-y["scores"]["activity"])/100
    attack = (y["king"]["pressure"]-x["king"]["pressure"])/8 + pawn_attack/max(1,own)*.25
    material = (b["material_balance"]-a["material_balance"])/300
    exchange = (end["phase_weight"]-initial["phase_weight"])/8
    # Global root volatility is not evidence that one line is riskier than another.
    risk = -delta("king_safety") - .3*delta("pawn_structure")
    if volatility is not None:
        risk += min(1,volatility/100)*max(0,-delta("king_safety"))
    values = [forcing/max(1,own), risk, threat-suppress, openness(replay)-openness(board),
              exchange, attack-delta("king_safety"), delta("activity")+threat-delta("pawn_structure"),
              threat+attack-material, flank/max(1,own), quiet/max(1,own)]
    return [clamp(v) for v in values]


def macro(vector, initial):
    if initial["phase"] == "Эндшпиль":
        return "endgame"
    tactical, _, initiative, _, _, attack, *_ = vector
    if attack >= .20:
        return "attack"
    if tactical >= .5:
        return "tactics"
    if attack <= -.15 or initiative <= -.25:
        return "defense"
    return "positional"


# Minimal differences on the native descriptor scales. Identical choices are
# missing evidence, not evidence of neutrality. Thresholds are heuristic.
MIN_CONTRAST = (.25,.07,.10,.10,.125,.10,.10,.12,.25,.25)


def relative_rank(chosen, alternatives, threshold):
    """Pairwise preference: +1 beats all alternatives, -1 loses to all.
    Only distinguishable counterfactual pairs contribute; no scale amplification.
    """
    comparisons=[1 if chosen-v>=threshold else -1 for v in alternatives
                 if abs(chosen-v)>=threshold]
    return (sum(comparisons)/len(comparisons),len(comparisons)) if comparisons else (None,0)


def analyze_choice(board, ply, played, cp_before, mate_before, raw_lines, effectiveness,
                   refutation=(), volatility=None, previous=None):
    lines = valid_lines(board, raw_lines)
    # Do not silently discard a forced-mate first line and reinterpret the rest.
    if any(isinstance(x,dict) and x.get("mate") is not None for x in raw_lines or []):
        return None
    alts = comparable(board, lines)
    if not is_choice_point(board, ply, cp_before, mate_before, lines, played, previous):
        return None
    selected = next((x for x in lines if x["pv"][0] == played.uci()), None)
    actual = selected["pv"] if selected else [played.uci(), *refutation]
    # Compare equal horizons (even number of plies) to avoid a tempo advantage.
    horizon = min(4, len(actual), *(len(x["pv"]) for x in alts))
    horizon -= horizon % 2
    if horizon < 2:
        return None
    initial = EXTRACTOR.extract(board)
    try:
        vectors = [line_vector(board,x["pv"][:horizon],initial,volatility) for x in alts]
        chosen = line_vector(board,actual[:horizon],initial,volatility)
    except (ValueError,TypeError):
        return None
    # Exclude the actual choice from its counterfactual mean when possible.
    others = [v for x,v in zip(alts,vectors) if x["pv"][0] != played.uci()]
    if not others:
        return None
    distribution = Counter(macro(v,initial) for v in vectors)
    rank={key:relative_rank(v,[o[i] for o in others],MIN_CONTRAST[i])
          for i,(key,v) in enumerate(zip(AXES,chosen))}
    return dict(is_choice_point=1, alt_count=len(alts),
                **{key:rank[key][0] for key in AXES},
                macro_type=macro(chosen,initial), move_effectiveness=effectiveness,
                opportunity={**{k:distribution[k]/len(vectors) for k in MACROS},
                             "_version":VERSION,"_comparisons":{k:rank[k][1] for k in AXES},
                             "_played":board.san(played),"_alternatives":[board.san(board.parse_uci(x["pv"][0])) for x in alts]})
