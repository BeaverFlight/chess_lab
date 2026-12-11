"""Deterministic, interpretable board geometry. Scores are not NNUE components."""
from collections import Counter

import chess

from app.engine.motif_detector import PIECE_VALUES, see
from app.services.pawn_structures import classify_pawn_structure

FEATURE_VERSION = 1
NOTE = "Позиционные признаки — объяснимые эвристики, а не декомпозиция NNUE. Шкалы не измеряют силу игрока напрямую."
AXES = ("activity", "bishop_quality", "knight_quality", "rook_quality", "king_safety",
        "pawn_structure", "space", "center_control", "coordination", "development")
VECTOR_AXES = AXES + ("material", "initiative", "queen_quality", "passed")
CENTER = chess.SquareSet([chess.D4, chess.E4, chess.D5, chess.E5])
WIDE_CENTER = chess.SquareSet(s for s in chess.SQUARES if 2 <= chess.square_file(s) <= 5 and 2 <= chess.square_rank(s) <= 5)
PHASE_WEIGHTS = {chess.KNIGHT: 1, chess.BISHOP: 1, chess.ROOK: 2, chess.QUEEN: 4}
MOBILE = (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)


def clamp(n):
    return round(max(0, min(100, n)), 2)


def average(items, default=50):
    items = list(items)
    return sum(items) / len(items) if items else default


def side_name(color):
    return "white" if color else "black"


def names(squares):
    return [chess.square_name(s) for s in sorted(squares)]


def relative_rank(square, color):
    rank = chess.square_rank(square)
    return rank if color else 7 - rank


def pos_key(board):
    return " ".join(board.fen(en_passant="legal").split()[:4])


def file_set(squares):
    return {chess.square_file(s) for s in squares}


def same_color(a, b):
    return (chess.square_file(a) + chess.square_rank(a) - chess.square_file(b) - chess.square_rank(b)) % 2 == 0


def material_bucket(board):
    def signature(color):
        counts = Counter(p.piece_type for p in board.piece_map().values() if p.color == color)
        return "+".join((str(counts[t]) if counts[t] > 1 else "") + label
                        for t, label in ((chess.QUEEN,"Q"), (chess.ROOK,"R"), (chess.BISHOP,"B"), (chess.KNIGHT,"N"))
                        if counts[t]) or "P"
    return signature(chess.WHITE) + "_vs_" + signature(chess.BLACK)


def _union(board, squares):
    result = chess.SquareSet()
    for s in squares:
        result |= board.attacks(s)
    return result


def _mobility(board, color, enemy_pawn_attacks):
    # Legal moves for each side, not pseudo moves through a pin. On the hypothetical
    # other turn discard en passant rights. SEE is only needed on contested squares.
    sim = board.copy(stack=False)
    if sim.turn != color:
        sim.turn = color
        sim.ep_square = None
    result = {s: [] for t in MOBILE for s in sim.pieces(t, color)}
    mobile_mask = sum(chess.BB_SQUARES[s] for s in result)
    for move in list(sim.generate_legal_moves(from_mask=mobile_mask)):
        if move.to_square in enemy_pawn_attacks:
            continue
        if sim.piece_type_at(move.to_square) == chess.KING:
            continue
        # A fast x-ray test uses occupancy after the move. Only contested
        # destinations need actual make/unmake and legal SEE recursion.
        occupied = (sim.occupied & ~chess.BB_SQUARES[move.from_square]) | chess.BB_SQUARES[move.to_square]
        contested = sim.attackers_mask(not color, move.to_square, occupied)
        capture = sim.is_capture(move)
        if capture and contested and see(sim, move) < 0:
            continue
        if not capture and contested:
            sim.push(move)
            unsafe = any(see(sim, reply) > 0 for reply in sim.generate_legal_captures(to_mask=chess.BB_SQUARES[move.to_square]))
            sim.pop()
            if unsafe:
                continue
        result[move.from_square].append(move.to_square)
    return result


def _side(board, color, phase_weight, attacks, pawn_attacks):
    enemy = not color
    own = board.occupied_co[color]
    pawns = board.pieces(chess.PAWN, color)
    opp_pawns = board.pieces(chess.PAWN, enemy)
    files, opp_files = file_set(pawns), file_set(opp_pawns)
    counts = Counter(chess.square_file(s) for s in pawns)
    isolated, doubled, passed, backward = [], [], [], []
    for s in pawns:
        f, r = chess.square_file(s), relative_rank(s, color)
        adjacent = {f - 1, f + 1}
        if not files & adjacent:
            isolated.append(s)
        if counts[f] > 1:
            doubled.append(s)
        if not any(abs(chess.square_file(t)-f) <= 1 and relative_rank(t,color) > r for t in opp_pawns):
            passed.append(s)
        front = s + (8 if color else -8)
        if 0 <= front < 64 and front in pawn_attacks[enemy] and not any(
                chess.square_file(t) in adjacent and relative_rank(t,color) <= r for t in pawns):
            backward.append(s)
    islands = sum(f - 1 not in files for f in files)
    mobility = _mobility(board, color, pawn_attacks[enemy])
    pieces = {}
    for t in MOBILE:
        for s in board.pieces(t, color):
            f, r = chess.square_file(s), relative_rank(s,color)
            record = {"square": chess.square_name(s), "piece": chess.piece_symbol(t).upper(),
                      "safe_mobility": len(mobility[s]), "safe_squares": names(mobility[s]),
                      "central": s in WIDE_CENTER, "protected": board.is_attacked_by(color,s)}
            if t == chess.BISHOP:
                central_pawns = [p for p in pawns if 2 <= chess.square_file(p) <= 5]
                bad_index = average((int(same_color(s,p)) for p in central_pawns), 0)
                record.update(bad_index=round(bad_index,3), bad=bad_index >= .6 and len(mobility[s]) <= 3,
                              good=len(mobility[s]) >= 4 and bad_index <= .5,
                              diagonal=len(board.attacks(s) & ~chess.SquareSet(own)))
            elif t == chess.KNIGHT:
                record.update(rim=f in (0,7), outpost=3 <= r <= 5 and s in pawn_attacks[color] and
                              not any(abs(chess.square_file(p)-f)==1 and relative_rank(p,color)>r for p in opp_pawns))
            elif t == chess.ROOK:
                record.update(open_file=f not in files and f not in opp_files,
                              semi_open=f not in files and f in opp_files, seventh=r==6,
                              connected=any(t2 != s and t2 in board.attacks(s) for t2 in board.pieces(chess.ROOK,color)),
                              doubled=any(t2 != s and chess.square_file(t2)==f and t2 in board.attacks(s) for t2 in board.pieces(chess.ROOK,color)))
            pieces[chess.square_name(s)] = record
    bishops = [p for p in pieces.values() if p["piece"]=="B"]
    knights = [p for p in pieces.values() if p["piece"]=="N"]
    rooks = [p for p in pieces.values() if p["piece"]=="R"]
    queens = [p for p in pieces.values() if p["piece"]=="Q"]
    king = board.king(color)
    home = 0 if color else 7
    king_file = chess.square_file(king) if king is not None else 4
    king_rank = chess.square_rank(king) if king is not None else home
    nearby = {f for f in (king_file-1,king_file,king_file+1) if 0 <= f < 8}
    shield = [s for s in pawns if chess.square_file(s) in nearby and
              relative_rank(s,color)-relative_rank(king,color) in (1,2)] if king is not None else []
    open_near = sum(f not in files and f not in opp_files for f in nearby)
    semi_near = sum(f not in files and f in opp_files for f in nearby)
    ring = chess.SquareSet(chess.BB_KING_ATTACKS[king]) | chess.SquareSet([king]) if king is not None else chess.SquareSet()
    pressure = sum(len(board.attackers(enemy,s)) for s in ring)
    castled = king_rank==home and king_file in (2,6) and not board.has_castling_rights(color)
    escape = sum(s not in attacks[enemy] and s not in chess.SquareSet(own) for s in ring if s!=king)
    luft = sum(relative_rank(s,color)>relative_rank(king,color) and s not in attacks[enemy] and s not in chess.SquareSet(own) for s in ring) if king is not None else 0
    minors = list(board.pieces(chess.KNIGHT,color)) + list(board.pieces(chess.BISHOP,color))
    developed = sum(chess.square_rank(s)!=home for s in minors)
    early_queen = phase_weight>=20 and developed<2 and any(chess.square_rank(s)!=home for s in board.pieces(chess.QUEEN,color))
    nonking = [s for s in chess.scan_forward(own) if board.piece_type_at(s)!=chess.KING]
    protected = [s for s in nonking if board.is_attacked_by(color,s)]
    hanging = [s for s in nonking if s not in protected and board.is_attacked_by(enemy,s)]
    space = sum(relative_rank(s,color)>=4 for s in attacks[color])
    central = len(attacks[color]&CENTER)
    pawn_central = len(pawn_attacks[color]&CENTER)
    wide = len(attacks[color]&WIDE_CENTER)
    initiative = sum(PIECE_VALUES.get(board.piece_type_at(target),0)>PIECE_VALUES[board.piece_type_at(s)]
                     for s in nonking for target in board.attacks(s)&chess.SquareSet(board.occupied_co[enemy]))
    enemy_king = board.king(enemy)
    if enemy_king is not None:
        initiative += len(attacks[color] & chess.SquareSet(chess.BB_KING_ATTACKS[enemy_king]))
    material = sum(PIECE_VALUES[t]*len(board.pieces(t,color)) for t in range(1,6))
    activity = average((min(100, p["safe_mobility"]*100/{"N":6,"B":9,"R":10,"Q":16}[p["piece"]]) for p in pieces.values()))
    scores = dict(
        activity=clamp(activity),
        bishop_quality=clamp(average(40+6*p["safe_mobility"]-35*p["bad_index"]+15*p["good"] for p in bishops)),
        knight_quality=clamp(average(35+8*p["safe_mobility"]+25*p["outpost"]-20*p["rim"] for p in knights)),
        rook_quality=clamp(average(35+4*p["safe_mobility"]+20*p["open_file"]+15*p["seventh"]+10*p["connected"] for p in rooks)),
        king_safety=clamp((45+12*len(shield)+12*castled-12*open_near-7*semi_near-5*pressure+3*escape) if phase_weight>8 else 50+8*escape-5*pressure),
        pawn_structure=clamp(90-12*len(isolated)-9*len(doubled)-9*len(backward)-5*max(0,islands-1)+8*len(passed)),
        space=clamp(space*100/32),
        center_control=clamp(central*12+pawn_central*8+wide*1.5),
        coordination=clamp(100*len(protected)/max(1,len(nonking))-8*len(hanging)),
        development=clamp(100*developed/max(1,len(minors))-15*early_queen+10*any(p["connected"] for p in rooks)) if phase_weight>16 else 50,
    )
    tags=[]
    if any(p["bad"] for p in bishops): tags.append("bad_bishop")
    if any(p["good"] for p in bishops): tags.append("good_bishop")
    if len(bishops)>=2 and any(not same_color(a,b) for a in board.pieces(chess.BISHOP,color) for b in board.pieces(chess.BISHOP,color)): tags.append("bishop_pair")
    if any(p["outpost"] for p in knights): tags.append("knight_outpost")
    if any(p["rim"] for p in knights): tags.append("knight_on_rim")
    if any(p["open_file"] for p in rooks): tags.append("rook_open_file")
    if any(p["seventh"] for p in rooks): tags.append("rook_7th_rank")
    if scores["king_safety"]<40 and phase_weight>8: tags.append("weak_king")
    if any(chess.square_file(s)==3 for s in isolated): tags.append("iqp")
    if passed: tags.append("passed_pawn")
    if doubled: tags.append("doubled_pawns")
    if any(p["safe_mobility"]<=1 for p in pieces.values()): tags.append("passive_pieces")
    return dict(material=material, material_counts={chess.piece_symbol(t).upper():len(board.pieces(t,color)) for t in range(1,6)}, bishop_pair="bishop_pair" in tags,
                minor_imbalance=len(bishops)-len(knights), pieces=pieces, safe_mobility={chess.piece_symbol(t).upper():sum(p["safe_mobility"] for p in pieces.values() if p["piece"]==chess.piece_symbol(t).upper()) for t in MOBILE},
                pawn_structure=dict(isolated=names(isolated), doubled=names(doubled), backward=names(backward), passed=names(passed), islands=islands, files=sorted(files)),
                king=dict(square=chess.square_name(king) if king is not None else None, castled=castled, castling_rights=board.has_castling_rights(color), shield=names(shield), open_files=open_near, semi_open_files=semi_near, pressure=pressure, escape=escape, luft=luft),
                center=dict(control=central,pawn_control=pawn_central,wide=wide), space=space,
                coordination=dict(protected=names(protected), hanging=names(hanging), total=len(nonking)),
                weak_complexes={key:names(s for s in WIDE_CENTER if same_color(s,reference) and s not in pawn_attacks[color] and s in attacks[enemy]) for key,reference in (("dark",chess.A1),("light",chess.B1))},
                initiative=initiative, developed=developed, early_queen=early_queen, scores=scores, tags=tags,
                queen_quality=clamp(average(35+4*p["safe_mobility"]+15*p["protected"]-20*early_queen for p in queens)))


class PositionFeatureExtractor:
    is_heuristic = True
    feature_version = FEATURE_VERSION

    def extract(self, board):
        if isinstance(board,str):
            board=chess.Board(board)
        phase_weight=min(24,sum(PHASE_WEIGHTS.get(t,0)*len(board.pieces(t,c)) for c in chess.COLORS for t in MOBILE))
        pawn_attacks={c:_union(board,board.pieces(chess.PAWN,c)) for c in chess.COLORS}
        attacks={c:_union(board,chess.scan_forward(board.occupied_co[c])) for c in chess.COLORS}
        sides={side_name(c):_side(board,c,phase_weight,attacks,pawn_attacks) for c in chess.COLORS}
        for side,opp in (("white","black"),("black","white")):
            sides[side]["material_balance"]=sides[side]["material"]-sides[opp]["material"]
            sides[side]["exchange_balance"]=sides[side]["material_counts"]["R"]-sides[opp]["material_counts"]["R"]
            sides[side]["material_imbalance"]={k:v-sides[opp]["material_counts"][k] for k,v in sides[side]["material_counts"].items()}
        phase="Эндшпиль" if phase_weight<=8 else "Дебют" if phase_weight>=20 and sum(s["developed"] for s in sides.values())<6 else "Миттельшпиль"
        structure=classify_pawn_structure(board)
        if structure.startswith("Изолированная"): structure="Изолированная ферзевая"
        elif structure.startswith("Староиндийский"): structure="Староиндийский центр"
        elif structure.startswith("Карлсбад"): structure="Карлсбад"
        elif structure.startswith("Нестандартная"): structure="Прочее"
        vector=[]
        for side in ("white","black"):
            s=sides[side]
            vector.extend([s["scores"][a]/100 for a in AXES]+[clamp(50+s["material_balance"]/20)/100, min(1,s["initiative"]/12), s["queen_quality"]/100,min(1,len(s["pawn_structure"]["passed"])/4)])
        return dict(feature_version=FEATURE_VERSION,is_heuristic=True,note=NOTE,phase=phase,phase_weight=phase_weight,
                    pawn_structure=structure,material_bucket=material_bucket(board),white=sides["white"],black=sides["black"],vector=vector)


def consequences(board, move):
    extractor=PositionFeatureExtractor()
    side=side_name(board.turn)
    before=extractor.extract(board)
    after_board=board.copy(stack=False)
    after_board.push(move)
    after=extractor.extract(after_board)
    a,b=before[side]["scores"],after[side]["scores"]
    return dict(side=side,before=a,after=b,delta={k:round(b[k]-a[k],2) for k in AXES},is_heuristic=True,note=NOTE)
