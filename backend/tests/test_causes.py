import chess
import pytest
from app.engine.motif_detector import causes, geometry


def audit(
    fen, played, best, reply, cp=250, after_cp=-200, mate=None, after_mate=None, loss=20, cpl=450
):
    b = chess.Board(fen)
    move = b.parse_san(played)
    after = b.copy()
    after.push(move)
    return causes(
        b,
        move,
        dict(pv=[b.parse_san(best).uci()], cp=cp, mate=mate),
        dict(pv=[after.parse_san(reply).uci()] if reply else [], cp=after_cp, mate=after_mate),
        dict(loss=loss, cpl_loss=cpl),
    )


def test_hanging_piece_missed_capture_and_defence():
    a, m, _ = audit("4k3/8/8/8/3r4/8/P2Q4/4K3 w - - 0 1", "a3", "Qxd4", "Rxd2")
    assert "Висящая фигура" in a and "Выгодное взятие" in m and "Защитный ход" in m


def test_mate_back_rank_and_quiet():
    a, m, _ = audit(
        "4r1k1/5ppp/8/8/8/8/P4PPP/6K1 w - - 0 1",
        "a3",
        "h3",
        "Re1#",
        cp=100000,
        mate=2,
        after_cp=-100000,
        after_mate=-1,
    )
    assert {"Мат по последней горизонтали", "Допущенный мат"} <= set(a)
    assert {"Упущенный мат", "Тихий ход"} <= set(m)


def test_exchange_below_normal_motif_threshold():
    a, _, bad = audit("3rk3/8/8/8/3r4/8/P2R4/4K3 w - - 0 1", "Rxd4", "Re2+", "Rxd4", cpl=75, loss=2)
    assert bad and a == ["Плохой размен"]


@pytest.mark.parametrize(
    "fen,san,index",
    [
        ("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1", "Nc7+", 0),
        ("4k3/3n4/8/8/8/3B4/8/4K3 w - - 0 1", "Bb5", 1),
        ("4k3/8/8/8/4B3/8/8/K3R3 w - - 0 1", "Bf5+", 2),
    ],
)
def test_geometry(fen, san, index):
    board = chess.Board(fen)
    assert geometry(board, board.parse_san(san))[index]


@pytest.mark.parametrize(
    "pieces,setup,best,other,allowed_tag,missed_tag",
    [
        ("r3k2r/8/8/3N4/8/8/8/4K3", "Rh7", "Nc7+", "Nf4", "Допущенная вилка", "Упущенная вилка"),
        ("4k2r/3n4/8/8/8/3B4/8/4K3", "Rh7", "Bb5", "Bc4", "Допущенная связка", "Упущенная связка"),
        (
            "4k2r/8/8/8/4B3/8/8/K3R3",
            "Rh7",
            "Bf5+",
            "Kb2",
            "Вскрытое нападение",
            "Упущенное вскрытое нападение",
        ),
    ],
)
def test_pv_attribution(pieces, setup, best, other, allowed_tag, missed_tag):
    before = chess.Board(pieces + " b - - 0 1")
    a, _, _ = audit(before.fen(), setup, "Kf8", best, cp=-100, after_cp=300)
    assert allowed_tag in a
    before.push_san(setup)
    _, m, _ = audit(before.fen(), other, best, None)
    assert missed_tag in m


def test_counterattack_after_attack():
    a, _, _ = audit("4k3/8/8/8/1b1r4/8/P2Q4/4K3 w - - 0 1", "a3", "Qxb4", "Rxd2")
    assert "Угроза после своей атаки" in a
