"""Import exchange UDiFF cash-market reports without merging NSE and BSE."""
import argparse
import csv
import datetime as dt
import hashlib
import io
import os
import re
from decimal import Decimal, InvalidOperation
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path
from broker_router import candle

HOME=Path(os.environ.get('GB_HOME',str(Path.home()/'greenbull-data')))
MAX_BYTES=32*1024*1024
FIELDS={'TradDt','Src','ISIN','TckrSymb','SctySrs','OpnPric','HghPric','LwPric','ClsPric','TtlTradgVol'}


def read_report(path):
    path=Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_BYTES: raise ValueError('unsafe or oversized report')
    if path.suffix.lower()=='.zip':
        with zipfile.ZipFile(path) as z:
            files=[x for x in z.infolist() if not x.is_dir()]
            if len(files)!=1 or not files[0].filename.lower().endswith('.csv') or files[0].file_size>MAX_BYTES: raise ValueError('invalid report archive')
            with z.open(files[0]) as source:raw=source.read(MAX_BYTES+1)
    else:
        with path.open('rb') as source:raw=source.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError('report too large')
    return raw


def parse(raw, exchange, day):
    if exchange not in ('NSE','BSE'): raise ValueError('invalid exchange')
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:raise ValueError('invalid report size')
    first=dt.date.fromisoformat(day)
    if first.isoformat()!=day:raise ValueError('invalid report date')
    hi=(first+dt.timedelta(days=1)).isoformat()
    reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
    if not FIELDS<=set(reader.fieldnames or []) or len(reader.fieldnames)!=len(set(reader.fieldnames)):
        raise ValueError('UDiFF headers missing or duplicated')
    result=[]; seen=set(); skipped=0
    for r in reader:
        if None in r or any(r.get(k) is None for k in FIELDS):raise ValueError('invalid report row shape')
        if r['TradDt'].strip()!=day or r['Src'].strip()!=exchange: raise ValueError('report identity mismatch')
        isin=r['ISIN'].strip(); series=r['SctySrs'].strip(); sym=r['TckrSymb'].strip()
        if not re.fullmatch(r'[A-Z0-9]{12}',isin) or not sym or len(sym)>80 or not series or len(series)>16: skipped+=1; continue
        try:
            values=[float(r[k]) for k in ('OpnPric','HghPric','LwPric','ClsPric')]
            raw_volume=r['TtlTradgVol'].strip()
            volume=Decimal(raw_volume) if 0<len(raw_volume)<=64 else Decimal('NaN')
            # This legacy REAL column must never round an exact exchange count.
            if not volume.is_finite() or not 0<=volume<=2**53-1 or volume!=volume.to_integral_value():
                raise ValueError('invalid or precision-limited exchange volume')
            _,o,h,l,c,v,_=candle((day,*values,int(volume),None),day,hi)
        except (ValueError,TypeError,InvalidOperation): skipped+=1; continue
        key=(isin,sym,series)
        if key in seen: raise ValueError('duplicate security series')
        seen.add(key); result.append((exchange,day,isin,sym,series,o,h,l,c,v))
    if not result: raise ValueError('no valid rows')
    return result,skipped


def connect(path):
    c=sqlite3.connect(path,timeout=30)
    c.execute('PRAGMA journal_mode=WAL')
    c.executescript('''CREATE TABLE IF NOT EXISTS eod (
        exchange TEXT,day TEXT,isin TEXT,symbol TEXT,series TEXT,o REAL,h REAL,l REAL,c REAL,volume REAL,
        PRIMARY KEY(exchange,day,isin,symbol,series));
    CREATE INDEX IF NOT EXISTS eod_isin ON eod(exchange,isin,day);
    CREATE TABLE IF NOT EXISTS reports (exchange TEXT,day TEXT,digest TEXT,rows INTEGER,skipped INTEGER,
        PRIMARY KEY(exchange,day));''')
    return c


def store(c,raw,exchange,day):
    digest=hashlib.sha256(raw).hexdigest()
    previous=c.execute('SELECT digest FROM reports WHERE exchange=? AND day=?',(exchange,day)).fetchone()
    if previous==(digest,): return 0
    if previous: raise ValueError('different report already imported; review revision manually')
    rows,skipped=parse(raw,exchange,day)
    with c:
        c.executemany('INSERT INTO eod VALUES (?,?,?,?,?,?,?,?,?,?)',rows)
        c.execute('INSERT INTO reports VALUES (?,?,?,?,?)',(exchange,day,digest,len(rows),skipped))
    return len(rows)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=['import','status'])
    p.add_argument('--file',type=Path); p.add_argument('--exchange',choices=['NSE','BSE']); p.add_argument('--day')
    a=p.parse_args(); HOME.mkdir(parents=True,exist_ok=True)
    with closing(connect(HOME/'gb_exchange.db')) as c:
        if a.command=='import':
            if not a.file or not a.exchange or not a.day: p.error('--file, --exchange and --day required')
            import shutil
            if shutil.disk_usage(HOME).free<5_000_000_000: p.error('storage reserve reached')
            print('Imported',store(c,read_report(a.file),a.exchange,a.day))
        print(c.execute('SELECT exchange,count(*),sum(rows),sum(skipped) FROM reports GROUP BY exchange').fetchall())

if __name__=='__main__': main()
