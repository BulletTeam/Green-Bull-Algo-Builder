"""Bounded local Groww SDK LTP probe. No orders or shared data."""
import argparse
import getpass
import json
import multiprocessing as mp
import os
import re
from time import monotonic, time_ns
from threading import Lock


def verify_account(session, token, ucc):
    from groww_readonly import _matched_profile
    from kotak_readonly import secret, NeoError
    token = secret(token)
    try:
        _matched_profile(session, {'Authorization': 'Bearer ' + token,
            'Accept': 'application/json', 'X-API-VERSION': '1.0'}, ucc)
    except NeoError as exc:
        if str(exc) == 'account_mismatch':
            raise ValueError('account mismatch') from None
        raise
    return token


def _sdk_child(pipe, token, ucc, instruments):
    # SDK exceptions/logging can contain sensitive broker data. Suppress all
    # child stdout/stderr; only fixed messages cross the private control pipe.
    try:
        with open(os.devnull, 'wb') as sink:
            os.dup2(sink.fileno(), 1)
            os.dup2(sink.fileno(), 2)
        import requests
        from growwapi import GrowwAPI, GrowwFeed
        from groww_stream import GrowwLtpSnapshots
        with requests.Session() as session:
            session.trust_env = False
            token = verify_account(session, token, ucc)
        pipe.send(('verified', 0))
        adapter = GrowwLtpSnapshots(instruments)
        feed = GrowwFeed(GrowwAPI(token))
        lock = Lock()
        last = [0]
        count = [0]

        def callback(meta):
            with lock:
                try:
                    count[0] += len(adapter.normalize(feed.get_ltp(), time_ns()//1000000))
                    now = monotonic()
                    if count[0] and now-last[0] >= 0.25:
                        pipe.send(('observed', count[0]))
                        last[0] = now
                except Exception:
                    # The parent invalidates the diagnostic on any bad batch.
                    pipe.send(('failed', 0))
                    os._exit(1)

        feed.subscribe_ltp(adapter.subscriptions(), on_data_received=callback)
        feed.consume()
        pipe.send(('ended', 0))
    except Exception:
        try:
            pipe.send(('failed', 0))
        except Exception:
            pass
    finally:
        pipe.close()


def run_probe(token, ucc, instruments, seconds=15, *, child=_sdk_child):
    if type(seconds) is not int or not 5 <= seconds <= 120:
        raise ValueError('invalid duration')
    if not isinstance(token, str) or not 1 <= len(token) <= 4096 or any(not 33<=ord(x)<=126 for x in token):
        raise ValueError('invalid token')
    if not isinstance(ucc, str) or not re.fullmatch('[A-Za-z0-9]{1,64}', ucc):
        raise ValueError('invalid account')
    if not isinstance(instruments, list) or not 1 <= len(instruments) <= 100:
        raise ValueError('invalid subscriptions')
    from groww_stream import GrowwLtpSnapshots
    instruments=GrowwLtpSnapshots(instruments).subscriptions()
    ctx = mp.get_context('spawn')
    receiver, sender = ctx.Pipe(duplex=False)
    process = ctx.Process(target=child, args=(sender, token, ucc, instruments), daemon=True)
    verified = False
    count = 0
    status = 'deadline'
    started = False
    deadline = monotonic()+seconds
    try:
        process.start()
        started = True
        sender.close()
        while monotonic() < deadline:
            if not receiver.poll(min(.1, max(0, deadline-monotonic()))):
                if not process.is_alive():
                    status = 'transport_ended'
                    break
                continue
            try:
                message = receiver.recv()
                if not isinstance(message,tuple) or len(message)!=2:
                    status='invalid_child_message'
                    break
                event,value=message
            except EOFError:
                status = 'transport_ended'
                break
            if event == 'verified' and not verified and type(value) is int and value == 0:
                verified = True
            elif event == 'observed' and verified and type(value) is int and count <= value <= 100000000:
                count = value
            elif event in ('failed','ended') and type(value) is int and value==0:
                status = 'transport_failed' if event == 'failed' else 'transport_ended'
                break
            else:
                status = 'invalid_child_message'
                break
    finally:
        sender.close()
        receiver.close()
        if started:
            if process.is_alive():
                process.terminate()
            process.join(1)
            if process.is_alive():
                process.kill()
                process.join(1)
            if process.is_alive():
                raise RuntimeError('SDK worker cleanup failed')
        process.close()
    return {'status':status, 'account_matched':verified, 'observations':count,
            'probe_passed': status=='deadline' and verified and count>0,
            'execution_eligible':False, 'live_orders_enabled':False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--confirm-read-only', action='store_true')
    parser.add_argument('--instrument', action='append', required=True, help='NSE:CASH:2885')
    parser.add_argument('--seconds', type=int, default=15)
    args = parser.parse_args(argv)
    if not args.confirm_read_only:
        parser.error('--confirm-read-only required')
    try:
        from groww_stream import GrowwLtpSnapshots
        instruments = [dict(zip(('exchange','segment','exchange_token'), value.split(':', 2)))
                       for value in args.instrument]
        instruments = GrowwLtpSnapshots(instruments).subscriptions()
        token = getpass.getpass('Groww access token: ').strip()
        ucc = getpass.getpass('Groww UCC: ').strip()
        result = run_probe(token, ucc, instruments, args.seconds)
        print(json.dumps(result, sort_keys=True))
        return 0 if result['probe_passed'] else 1
    except Exception:
        print(json.dumps({'status':'probe_failed','live_orders_enabled':False}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
