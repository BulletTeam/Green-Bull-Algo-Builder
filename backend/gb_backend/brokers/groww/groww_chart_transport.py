"""Bounded, read-only Groww SDK snapshot relay for a trusted chart worker."""
import json
import multiprocessing as mp
import os
from threading import Event, Thread, Lock
from time import monotonic, time_ns

MAX_MESSAGE = 65536


def _send(pipe, kind, **fields):
    payload = json.dumps({'kind': kind, **fields}, allow_nan=False,
                         separators=(',', ':')).encode('utf-8')
    if len(payload) > MAX_MESSAGE:
        raise ValueError('message too large')
    pipe.send_bytes(payload)


def sdk_child(pipe, token, ucc, instruments):
    try:
        with open(os.devnull, 'wb') as sink:
            os.dup2(sink.fileno(), 1)
            os.dup2(sink.fileno(), 2)
        import requests
        from threading import Lock
        from growwapi import GrowwAPI, GrowwFeed
        from groww_sdk_probe import verify_account
        from groww_stream import GrowwLtpSnapshots, SEGMENTS
        with requests.Session() as session:
            session.trust_env = False
            token = verify_account(session, token, ucc)
        adapter = GrowwLtpSnapshots(instruments)
        reverse = {v:k for k,v in SEGMENTS.items()}
        feed = GrowwFeed(GrowwAPI(token))
        lock = Lock()
        _send(pipe, 'verified')

        def callback(meta):
            with lock:
                try:
                    rows = adapter.normalize(feed.get_ltp(), time_ns()//1000000)
                    if not rows:
                        return
                    ltp = {}
                    for row in rows:
                        ex, seg = reverse[row['segment']]
                        ltp.setdefault(ex, {}).setdefault(seg, {})[row['token']] = {
                            'tsInMillis': row['broker_time_ms'], 'ltp': row['ltp']}
                    _send(pipe, 'snapshot', ltp=ltp)
                except Exception:
                    try:_send(pipe, 'failed')
                    finally:os._exit(1)

        feed.subscribe_ltp(adapter.subscriptions(), on_data_received=callback)
        feed.consume()
        _send(pipe, 'ended')
    except Exception:
        try:_send(pipe, 'failed')
        except Exception:pass
    finally:
        pipe.close()


class _Relay:
    """SDK-like local snapshot source. Only the reader thread invokes callbacks."""
    def __init__(self):
        self.callback = None
        self.snapshot = None
        self.instruments = None

    def subscribe_ltp(self, instruments, on_data_received):
        if self.callback is not None:raise RuntimeError('already subscribed')
        self.instruments = instruments
        self.callback = on_data_received

    def get_ltp(self):
        return self.snapshot


def chart_factory(token, ucc, *, seconds=120, startup_seconds=15, child=sdk_child):
    return _relay_factory(token, ucc, seconds, 120, startup_seconds, child)


def market_chart_factory(token, ucc, *, seconds, startup_seconds=15, child=sdk_child):
    from groww_market_window import MAX_MARKET_SECONDS
    return _relay_factory(token, ucc, seconds, MAX_MARKET_SECONDS, startup_seconds, child)


def _relay_factory(token, ucc, seconds, maximum, startup_seconds, child):
    """Return an inbox factory for MarketDataEngine.start_groww(callback_mode=True).

    Only a trusted caller may obtain the token and bind it to a verified owner.
    One bounded observation window, not an automatic broker session manager.
    """
    import re
    if not isinstance(token,str) or not 1<=len(token)<=4096 or not isinstance(ucc,str) or not re.fullmatch('[A-Za-z0-9]{1,64}',ucc):
        raise ValueError('invalid broker credentials')
    if type(seconds) is not int or not 5<=seconds<=maximum or type(startup_seconds) is not int or not 1<=startup_seconds<=30:
        raise ValueError('invalid transport duration')

    # The entire diagnostic, including retries, shares one absolute deadline.
    deadline = monotonic()+seconds

    def open_feed(inbox):
        remaining = deadline-monotonic()
        if remaining < 1:
            raise RuntimeError('transport deadline exhausted')
        relay = _Relay()
        inbox.subscribe(relay)
        ctx = mp.get_context('spawn')
        reader, writer = ctx.Pipe(duplex=False)
        process = ctx.Process(target=child,args=(writer,token,ucc,relay.instruments),daemon=True)
        stop = Event()
        ready = Event()
        verified = Event()

        def pump():
            retryable = False
            try:
                while not stop.is_set() and monotonic()<deadline:
                    if not reader.poll(.05):
                        if not process.is_alive():
                            # Only the explicit verified 'ended' frame authorizes
                            # a reconnect. A clean exit alone is not evidence.
                            break
                        continue
                    msg=json.loads(reader.recv_bytes(MAX_MESSAGE))
                    if stop.is_set() or monotonic()>=deadline:break
                    if not isinstance(msg,dict):raise ValueError('invalid message')
                    if msg=={'kind':'verified'} and not verified.is_set():
                        verified.set();ready.set()
                    elif verified.is_set() and set(msg)=={'kind','ltp'} and msg['kind']=='snapshot' and isinstance(msg['ltp'],dict):
                        relay.snapshot={'ltp':msg['ltp']}
                        relay.callback(None)
                    elif msg=={'kind':'ended'} and verified.is_set():
                        retryable = True
                        break
                    else:break
            except EOFError:
                # An ambiguous child exit (including a crash) is not retried.
                pass
            except (OSError,ValueError,RuntimeError,TypeError):
                pass
            finally:
                if not stop.is_set():
                    if monotonic() >= deadline:inbox.close()
                    else:inbox.transport_failed(retryable=retryable)
                ready.set()

        started=False
        cleaned=False
        cleanup_lock=Lock()
        thread=Thread(target=pump,daemon=True)

        def cleanup():
            nonlocal cleaned
            with cleanup_lock:
                if cleaned:return
                stop.set()
                # Revoke queued observation delivery before stopping the child.
                # A normal caller-initiated close is terminal, not a retry.
                inbox.close()
                if started:
                    if process.is_alive():process.terminate()
                    process.join(1)
                    if process.is_alive():process.kill();process.join(1)
                    if process.is_alive():raise RuntimeError('transport cleanup failed')
                if thread.ident is not None:thread.join(1)
                if thread.is_alive():raise RuntimeError('transport reader cleanup failed')
                reader.close();writer.close();process.close()
                cleaned=True

        try:
            process.start();started=True;writer.close();thread.start()
            budget=max(0,min(deadline-monotonic(),startup_seconds))
            if not ready.wait(budget) or not verified.is_set() or monotonic()>=deadline:
                raise RuntimeError('transport verification failed')
            return cleanup
        except BaseException:
            inbox.close()
            cleanup()
            raise
    return open_feed


def execution_depth_child(pipe,token,ucc,contract):
    """Isolated SDK reader; raw credentials never enter logs or messages."""
    try:
        with open(os.devnull,"wb") as sink:
            os.dup2(sink.fileno(),1);os.dup2(sink.fileno(),2)
        import requests
        from threading import Lock
        from growwapi import GrowwAPI,GrowwFeed
        from groww_sdk_probe import verify_account
        from groww_stream import normalize_execution_depth
        with requests.Session() as session:
            session.trust_env=False
            token=verify_account(session,token,ucc)
        feed=GrowwFeed(GrowwAPI(token));lock=Lock();sent=False
        _send(pipe,"verified")
        def callback(meta):
            nonlocal sent
            with lock:
                if sent:return
                try:depth=normalize_execution_depth(feed.get_market_depth(),contract,time_ns()//1000000)
                except ValueError:return
                _send(pipe,"depth",depth=depth);sent=True
        feed.subscribe_market_depth([{k:contract[k] for k in ("exchange","segment","exchange_token")}],
            on_data_received=callback)
        feed.consume()
        _send(pipe,"ended")
    except Exception:
        try:_send(pipe,"failed")
        except Exception:pass
    finally:pipe.close()


def read_execution_depth(token,ucc,contract,*,clock,seconds=4,child=execution_depth_child):
    """One bounded subscription, independently account-matched. The parent
    validates exact identity and timestamp again; no reusable send permit.
    """
    from kotak_readonly import NeoError
    if type(seconds) is not int or not 1<=seconds<=5:raise ValueError("invalid depth timeout")
    ctx=mp.get_context("spawn");receiver,sender=ctx.Pipe(duplex=False)
    process=ctx.Process(target=child,args=(sender,token,ucc,contract),daemon=True)
    started=False;verified=False;deadline=monotonic()+seconds
    try:
        process.start();started=True;sender.close()
        while monotonic()<deadline:
            if not receiver.poll(min(.1,max(0,deadline-monotonic()))):
                if not process.is_alive():break
                continue
            try:msg=json.loads(receiver.recv_bytes(MAX_MESSAGE))
            except (EOFError,OSError,ValueError):break
            if msg=={"kind":"verified"} and not verified:
                verified=True;continue
            if verified and msg.get("kind")=="depth":
                from groww_quotes import validate_sdk_depth
                return validate_sdk_depth(msg.get("depth"),contract,clock())
            break
        raise NeoError("execution_depth_unavailable")
    finally:
        receiver.close();sender.close()
        if started:
            if process.is_alive():process.terminate()
            process.join(1)
            if process.is_alive():process.kill();process.join(1)
            if process.is_alive():raise RuntimeError("SDK depth cleanup failed")
        process.close()
