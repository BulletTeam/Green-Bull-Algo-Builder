"""Fair bounded equity sync using the existing ingestion API and durable state."""
import argparse
import datetime as dt
import fcntl
import time
from pathlib import Path

import equity_ingest as eq


def due_tasks(c, mode, limit, stamp, *, pool=None, final_reference=None):
    datasets = ('daily_bars',) if mode == 'prices' else eq.DATASETS
    # Select least recently attempted tasks first; unknown tasks are highest priority.
    universe = c.execute('SELECT isin,symbol FROM universe WHERE active=1').fetchall()
    states = {(i,d):(a,s) for i,d,a,s in c.execute('SELECT isin,dataset,last_attempt,status FROM sync_state')}
    if mode=='prices' and pool is not None:
        from gb_backend.database.pg_market import yahoo_attempts
        with pool.transaction() as connection:
            attempts=yahoo_attempts(connection,[i for i,_ in universe])
        states={(i,'daily_bars'):(a['finished_at'],'ok' if a['state']=='imported' else 'error')
                for (i,s),a in attempts.items() if a['state'] not in ('paused','low_storage') and (i,s) in universe}
    repairs=[]
    if mode=='prices' and pool is not None:
        repairs=eq.due_daily_repairs(pool,universe,stamp,final_reference=final_reference,limit=limit)
    repairing={(i,s) for i,s,_ in repairs}
    tasks = []
    now = dt.datetime.fromisoformat(stamp)
    for isin, symbol in universe:
        if (isin,symbol) in repairing:continue
        for dataset in datasets:
            last, status = states.get((isin,dataset),(None,None))
            cooldown = 86400 if mode == 'prices' else 7*86400
            if status == 'error': cooldown = 3600
            if last and (now-dt.datetime.fromisoformat(last)).total_seconds() < cooldown:
                continue
            tasks.append((last or '', isin, symbol, dataset))
    tasks.sort()
    return [(i,s,'repair:'+day) for i,s,day in repairs]+[(i,s,d) for _,i,s,d in tasks[:max(0,limit-len(repairs))]]


def run(c, mode, limit, ticker_factory, delay=1, **runtime):
    count = 0
    for isin,symbol,dataset in due_tasks(c,mode,limit,eq.now(),pool=runtime.get("pool"),final_reference=runtime.get("final_reference")):
        try:
            ticker = ticker_factory(symbol+'.NS')
            if dataset == 'daily_bars' or dataset.startswith('repair:'):
                args=dict(runtime)
                if dataset.startswith('repair:'):args['repair_day']=dataset.split(':',1)[1]
                try:
                    n = eq.save_prices(c,isin,ticker,**args)
                except eq.InvalidCompletedPriceResponse as exc:
                    if not exc.maximum_scope or dataset.startswith('repair:'):raise
                    n = eq.save_prices(c,isin,ticker,recent_only=True,**args)
                eq.mark(c,isin,dataset,'ok',str(n))
            else:
                ok = eq.save_snapshot(c,isin,ticker,dataset)
                eq.mark(c,isin,dataset,'ok' if ok else 'unavailable')
        except InterruptedError:
            return 3
        except Exception as exc:
            eq.mark(c,isin,dataset,'error',type(exc).__name__)
            if 'ratelimit' in type(exc).__name__.lower():
                print('Yahoo rate limited; stopping batch',flush=True)
                return 2
        count += 1
        if delay: time.sleep(delay)
    print('equity tasks attempted:',count,flush=True)
    return 0


def main():
    p = argparse.ArgumentParser()
    p.add_argument('mode',choices=['prices','fundamentals'])
    p.add_argument('--limit',type=int,default=100)
    a = p.parse_args()
    if not 1 <= a.limit <= 1000: p.error('invalid limit')
    if not (eq.HOME/'gb_equity.db').is_file(): p.error('initialize universe first')
    import yfinance as yf
    with open(eq.HOME/'.equity_sync.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        c=eq.connect()
        try:
            if a.mode=='prices':
                with eq.configured_price_runtime(eq.HOME) as runtime:
                    if runtime.get('pool') is not None and (eq.HOME/'exchange_sync.enabled').is_file():
                        from gb_backend.reliability.guardian import ingestion_guard
                        def check():
                            reason=ingestion_guard(eq.HOME,runtime.get('reserve_bytes',1_000_000_000),volumes=runtime.get('volumes',()))
                            if reason:raise InterruptedError(reason)
                        try:
                            runtime['final_reference']=eq.finalized_daily_reference(runtime['pool'],dt.datetime.now(eq.IST),check=check)
                        except InterruptedError:return 3
                        except eq.DailyReferenceRateLimit:return 2
                        except Exception as exc:
                            print('Final report unavailable:',type(exc).__name__,flush=True)
                    return run(c,a.mode,a.limit,yf.Ticker,**runtime)
            return run(c,a.mode,a.limit,yf.Ticker)
        finally: c.close()

if __name__=='__main__': raise SystemExit(main())
