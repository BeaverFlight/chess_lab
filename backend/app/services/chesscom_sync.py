import asyncio
import re

import httpx

from app.services.pgn_importer import import_pgn


async def sync(username, months):
    if not re.fullmatch(r"[A-Za-z0-9_-]{2,50}", username):
        raise ValueError("Проверьте имя пользователя Chess.com")
    base = f"https://api.chess.com/pub/player/{username.lower()}/games"
    counts = {"added": 0, "duplicates": 0, "skipped": 0}
    async with httpx.AsyncClient(
        timeout=30, headers={"User-Agent": "ChessLab/1.0 (local chess analysis)"}
    ) as client:
        response = await client.get(base + "/archives")
        response.raise_for_status()
        for archive in response.json()["archives"][-months:]:
            if not archive.startswith(base + "/"):
                continue
            response = await client.get(archive)
            response.raise_for_status()
            for item in response.json()["games"]:
                if item.get("rules") != "chess" or not item.get("pgn"):
                    counts["skipped"] += 1
                    continue
                result = await asyncio.to_thread(import_pgn, item["pgn"], item)
                for key, value in result.items():
                    counts[key] += value
    return counts
