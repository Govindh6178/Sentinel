"""Create a consistent, integrity-checked SQLite backup without overwriting a file."""
import argparse
from contextlib import closing
from pathlib import Path
import sqlite3


def backup(database, destination):
    src=Path(database).resolve(strict=True)
    target=Path(destination)
    with closing(sqlite3.connect(src.as_uri()+"?mode=ro",uri=True)) as source:
        if not source.execute("SELECT 1 FROM sqlite_master WHERE name='incidents'").fetchone():
            raise ValueError("Not a Sentinel workspace")
        target.touch(mode=0o600,exist_ok=False)
        with closing(sqlite3.connect(target)) as copy:
            source.backup(copy)
            if copy.execute("PRAGMA integrity_check").fetchone()!=("ok",):
                raise RuntimeError("Backup verification failed")
    print("Verified SQLite snapshot")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("destination")
    args=parser.parse_args()
    backup(args.database,args.destination)
