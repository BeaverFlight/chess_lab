# Evaluation cache v11

The migration creates eval_cache_v2 without deleting eval_cache or reviews.
Old keys are opaque SHA-256 hashes. On a v2 miss, the application tries the
old key using the current configuration and profiles recovered from previous
job telemetry, including known quick/deep depths. A successful lookup is
promoted lazily; the old row remains intact. Old entries with unknown engine
binary/path/mtime or unavailable settings may not be recoverable. Ambiguous
old halfmove-clock keys are deliberately not promoted. No bulk re-analysis
or destructive migration is required.

The practical cache ignores Threads and Hash but retains the engine executable
identity. It accepts results at least as deep and with at least as many PVs,
trimming extra PVs. This is practical reuse, not identical-search reproducibility.
A per-review cache prevents repeat SQL lookups for completed positions.
Unfinished searches are not cached. The key retains the halfmove clock,
castling rights, legal en passant state and reversible history with its anchor;
fullmove numbers are ignored. Queue order groups common first 16 halfmoves.

Existing settings and reviewed games are unaffected. To back up before upgrading,
stop ChessLab and copy the data directory (including SQLite WAL sidecars, if
present), or use SQLite's backup API. Downgrade requires restoring that backup
because older binaries reject database version 11.


## v12: completed iterations, bounded retries and PV hints

New searches keep the most recent complete ordered MultiPV iteration with
exact scores (not lower/upper bounds). A partial target, e.g. depth 18 of 22,
is stored under actual depth 18. It can satisfy depth 16, never depth 22.
A graceful interruption or hard watchdog also checkpoints the latest fully
received iteration. If none completed, provisional output is not cached.
Existing v11/legacy evaluations are preserved; their original UCI stream is
unavailable, so their historical iteration completeness cannot be verified.

Identical concurrent requests share one search (same position, practical
engine identity, depth, MultiPV, time/retry budgets). Cancellation of a waiter
does not cancel the owner; an owner cancellation releases the request.
The batch retries a time-limited incomplete search immediately on the same
engine, preserving live TT. The default is one additional attempt; configure
0–2 in Settings. A 10 second limit may therefore cost up to about 20 seconds
of UCI search per request by default. Hard watchdog failures are not retried.
Repeated requests in one review reuse the final partial result rather than
repeatedly spending the same budget; a new review can search again.

PV hints index up to the first four child positions of each saved principal
variation, keeping one hint per engine/position. They record the parent depth,
rank, distance and remaining moves. Hints are shown in batch diagnostics,
not treated as independent child scores and not injected into Stockfish.
UCI cannot restore the transposition table from a PV. Existing cache rows
are not bulk expanded because their position keys are opaque; new saves,
legacy promotions and first hits on retained v11 rows populate hints.

Migration v12 adds eval_pv_hints; it does not delete or rewrite v11 or older
rows, reviews or training data. Disable "Искать в старом кэше" in Settings
to stop consulting legacy rows for new jobs. To inspect row counts and,
only if desired, purge old rows, stop ChessLab and run from backend/:

    ../.venv/bin/python -m app.engine.cache_admin
    ../.venv/bin/python -m app.engine.cache_admin --purge-legacy --yes

The purge creates a SQLite backup first and deletes only eval_cache rows.
It preserves the table for compatibility. It does not shrink the file
automatically (freed pages can be reused). Restore the backup if necessary.
