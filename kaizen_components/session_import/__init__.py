"""Provider transcript import: pure parsers, registered sessions, incremental reconcile.

Nothing here imports automatically, and nothing here persists raw JSONL, payload blobs, hidden
reasoning, or credentials. Imported values are bounded text beside the hash of the full original.
"""
