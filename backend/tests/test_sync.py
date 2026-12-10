import httpx
from app.services import chesscom_sync
from conftest import PGN


def test_sync_month_limit_and_repeat(client, monkeypatch):
    base = "https://api.chess.com/pub/player/student/games"

    def remote(request):
        if str(request.url) == base + "/archives":
            return httpx.Response(200, json={"archives": [base + "/2025/01", base + "/2025/02"]})
        assert str(request.url) == base + "/2025/02"
        return httpx.Response(
            200,
            json={
                "games": [
                    {"pgn": PGN, "url": "https://www.chess.com/game/live/1", "rules": "chess"},
                    {"rules": "bughouse"},
                ]
            },
        )

    real = httpx.AsyncClient
    monkeypatch.setattr(
        chesscom_sync.httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(remote), **kw),
    )
    args = {"username": "Student", "months": 1}
    assert client.post("/api/games/sync", json=args).json() == {
        "added": 1,
        "duplicates": 0,
        "skipped": 1,
    }
    assert client.post("/api/games/sync", json=args).json()["duplicates"] == 1
    assert len(client.get("/api/games").json()) == 1
