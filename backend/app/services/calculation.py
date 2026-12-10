"""Blind calculation journal. Feedback is a snapshot of the reviewed game."""

import json

import chess

from app.db.database import db


def line_from(board, tokens):
    board = board.copy(stack=False)
    line = []
    for token in tokens or []:
        try:
            move = board.parse_uci(token)
        except (TypeError, ValueError):
            break
        if move not in board.legal_moves:
            break
        line.append(move)
        board.push(move)
    return line


def load(conn, game_id, ply):
    row = conn.execute(
        """SELECT m.fen,m.uci,m.san,m.side,g.white,g.black,r.best,r.cp_before,r.mate_before,
        r.pv,r.top_lines,r.refutation_pv,j.answer,j.feedback,j.created
        FROM moves m JOIN games g ON g.id=m.game_id LEFT JOIN reviews r USING(game_id,ply)
        LEFT JOIN calculation_journal j USING(game_id,ply) WHERE m.game_id=? AND m.ply=?""",
        (game_id, ply),
    ).fetchone()
    if row is None:
        raise KeyError("Позиция не найдена")
    if not row["answer"] and (row["cp_before"] is None or not row["best"]):
        raise ValueError("Для этой позиции нужен разбор движка")
    return row


def view(row):
    return dict(
        fen=row["fen"],
        side=row["side"],
        players=row["white"] + " — " + row["black"],
        answer=json.loads(row["answer"]) if row["answer"] else None,
        feedback=json.loads(row["feedback"]) if row["feedback"] else None,
        created=row["created"],
    )


def position(game_id, ply):
    with db() as conn:
        return view(load(conn, game_id, ply))


def assess(row, answer):
    board = chess.Board(row["fen"])

    def parse(pos, token):
        try:
            move = pos.parse_san(token)
        except ValueError as exc:
            raise ValueError(f"Недопустимый ход: {token}") from exc
        if move not in pos.legal_moves:
            raise ValueError("Ход не разрешён в этой позиции")
        return move

    primary = parse(board, answer["candidate"])
    alternative = parse(board, answer["alternative"]) if answer["alternative"] else None
    if primary == alternative:
        raise ValueError("Выберите два разных хода-кандидата")
    after = board.copy(stack=False)
    after.push(primary)
    predicted = parse(after, answer["reply"]) if answer["reply"] else None
    if after.is_game_over():
        if predicted:
            raise ValueError("Позиция завершена")
    elif not predicted:
        raise ValueError("Укажите ожидаемый ответ соперника")
    best = parse(board, row["best"])
    lines = [line_from(board, json.loads(row["pv"] or "[]"))]
    lines.extend(
        line_from(board, item.get("pv"))
        for item in json.loads(row["top_lines"] or "[]")
    )
    if primary.uci() == row["uci"]:
        lines.insert(
            0, [primary, *line_from(after, json.loads(row["refutation_pv"] or "[]"))]
        )
    line = next((v for v in lines if len(v) > 1 and v[0] == primary), [])
    reply = line[1] if line else None
    cp = row["cp_before"] * (1 if board.turn else -1)
    estimate = "better" if cp >= 100 else "worse" if cp <= -100 else "equal"
    return dict(
        candidate=board.san(primary),
        alternative=board.san(alternative) if alternative else None,
        prediction=after.san(predicted) if predicted else None,
        best=board.san(best),
        played=row["san"],
        candidate_result="first"
        if primary == best
        else "second"
        if alternative == best
        else "absent",
        reply_match=predicted == reply if reply else None,
        expected=after.san(reply) if reply else None,
        engine_line=board.variation_san(line[:6]) if line else None,
        terminal=after.is_game_over(),
        cp=cp,
        mate=None
        if row["mate_before"] is None
        else row["mate_before"] * (1 if board.turn else -1),
        estimate=estimate,
        estimate_match=estimate == answer["estimate"],
    )


def submit(game_id, ply, answer):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = load(conn, game_id, ply)
        if row["answer"]:
            if json.loads(row["answer"]) != answer:
                raise ValueError("Первый ответ уже записан. Откройте его в журнале.")
            return view(row)
        feedback = assess(row, answer)
        conn.execute(
            "INSERT INTO calculation_journal(game_id,ply,answer,feedback) VALUES(?,?,?,?)",
            (
                game_id,
                ply,
                json.dumps(answer, ensure_ascii=False),
                json.dumps(feedback, ensure_ascii=False),
            ),
        )
        return view(load(conn, game_id, ply))
