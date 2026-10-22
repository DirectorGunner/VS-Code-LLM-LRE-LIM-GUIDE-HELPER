"""Keep captured protected-folder behavior available until managed storage retirement."""


def pending_protected_prefixes(conn, *, canonicalize):
    """An unretired source remains authoritative until the cutover removes it atomically."""
    if not conn.execute("PRAGMA table_info(private_policy)").fetchall():
        return None
    rows = conn.execute("SELECT body FROM private_policy WHERE status='active' AND trigger='protected-path'")
    prefixes = []
    for (body,) in rows:
        for line in (body or "").splitlines():
            value = canonicalize(line)
            if value:
                prefixes.append(value)
    return prefixes
