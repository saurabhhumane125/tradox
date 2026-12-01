"""Restore reviewed historical records offline, without overwriting populated tables."""
import argparse
from contextlib import closing
import csv
import hashlib
import json
from pathlib import Path
import sqlite3

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = ROOT / 'data' / 'snapshots'


def verify_manifest(root: Path = ROOT) -> int:
    manifest = json.loads((root / 'data/snapshots/manifest.json').read_text(encoding='utf-8'))
    for entry in manifest['files']:
        path = (root / entry['path']).resolve()
        path.relative_to(root.resolve())
        if path.stat().st_size != entry['bytes']:
            raise ValueError(f"Artifact size mismatch: {entry['path']}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry['sha256']:
            raise ValueError(f"Artifact checksum mismatch: {entry['path']}")
    return len(manifest['files'])


def restore_table(db_path: Path, table: str, schema: str, columns: list[str], rows) -> int:
    if table not in {'daily_candles', 'intraday_candles', 'swing_audits'}:
        raise ValueError('Unsupported snapshot table')
    # Standalone offline import, not an application runtime service connection.
    with closing(sqlite3.connect(db_path, timeout=30)) as conn, conn:
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('PRAGMA busy_timeout=30000')
        conn.execute('BEGIN IMMEDIATE')
        conn.execute(schema.replace('CREATE TABLE ', 'CREATE TABLE IF NOT EXISTS ', 1))
        if conn.execute(f'SELECT 1 FROM "{table}" LIMIT 1').fetchone():
            print(f'Skip {table}: existing table is not empty.')
            return 0
        fields = ','.join('"' + column.replace('"', '""') + '"' for column in columns)
        marks = ','.join('?' for _ in columns)
        before = conn.total_changes
        conn.executemany(f'INSERT OR IGNORE INTO "{table}" ({fields}) VALUES ({marks})', rows)
        count = conn.total_changes - before
        print(f'Restored {table}: {count} rows.')
        return count


def restore_csv(path: Path, db_path: Path, table: str, schema: str) -> int:
    with path.open(encoding='utf-8', newline='') as handle:
        reader = csv.reader(handle)
        columns = next(reader)
        rows = ([None if value == '' else value for value in row] for row in reader)
        return restore_table(db_path, table, schema, columns, rows)


def intraday_rows():
    for path in sorted((ROOT / 'data/processed/features').glob('*_features.parquet')):
        symbol, timeframe, _ = path.stem.rsplit('_', 2)
        if timeframe == 'day':
            continue
        frame = pl.read_parquet(path)
        if 'datetime' not in frame.columns:
            continue
        columns = ['datetime', 'open', 'high', 'low', 'close', 'volume']
        for row in frame.select(columns).drop_nulls().iter_rows():
            yield (symbol, timeframe, *row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=ROOT / 'data')
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    print(f'Verified {verify_manifest()} artifact checksums.')
    if args.verify_only:
        return
    schemas = json.loads((SNAPSHOT / 'schema.json').read_text(encoding='utf-8'))
    args.data_dir.mkdir(parents=True, exist_ok=True)
    restore_csv(SNAPSHOT / 'daily_candles.csv', args.data_dir / 'tradox.db', 'daily_candles', schemas['daily_candles'])
    restore_table(args.data_dir / 'tradox.db', 'intraday_candles', schemas['intraday_candles'],
                  ['symbol', 'interval', 'datetime', 'open', 'high', 'low', 'close', 'volume'], intraday_rows())
    restore_csv(SNAPSHOT / 'forecast_audits.csv', args.data_dir / 'predictions_audit.db', 'swing_audits', schemas['swing_audits'])
    print('Historical snapshot restored. Configure credentials and refresh for current data.')


if __name__ == '__main__':
    main()
