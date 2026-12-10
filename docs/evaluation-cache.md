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
