"""Open one database file through pyturso from a separate process and print its parents row count.

The Turso engine test runs this by path to prove no connection is held between operations: pyturso refuses a second
process while one holds the file, so this succeeds only when the engine has released its connection.
"""

from __future__ import annotations

import sys

import turso


def main(path: str) -> int:
    connection = turso.connect(path, isolation_level=None)
    try:
        print(connection.execute("SELECT COUNT(*) FROM parents").fetchall()[0][0])
    finally:
        connection.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
