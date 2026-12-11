"""Chronological grouping, shared aggregation with the profile."""
from collections import defaultdict


def groups(games, window="month"):
    if window=="25":
        return [(f"{i+1}–{i+len(games[i:i+25])}",games[i:i+25]) for i in range(0,len(games),25)]
    result=defaultdict(list)
    for game in games:
        date=game["played"][:7]
        if len(date)==7 and date[:4].isdigit() and date[5:].isdigit() and 1<=int(date[5:])<=12:
            result[date].append(game)
    return sorted(result.items())
