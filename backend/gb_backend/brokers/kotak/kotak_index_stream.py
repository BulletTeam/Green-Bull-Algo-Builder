"""Bounded read-only Kotak native_batch index stream probe; no trading routes."""
import datetime as dt
import json
import re
import struct
import time
from decimal import Decimal
from urllib.parse import urlsplit
from kotak_readonly import NeoError,secret,unique,reject_constant
from kotak_quotes import INDICES
from kotak_scrip_packets import SEGMENTS,decode_scrips,parse_subscriptions
from live_tick_cache import LiveTickCache
from async_tick_writer import AsyncTickWriter, WriterError

EX={1:"nse_cm",5:"bse_cm"}
MAX_FRAME=1024*1024

def feed_url(value):
    if not isinstance(value,str):raise NeoError("invalid_feed_url")
    p=urlsplit(value)
    if (p.scheme not in ("https","wss") or not p.hostname or
        not p.hostname.endswith(".kotaksecurities.com") or p.netloc!=p.hostname or
        not re.fullmatch(r"[a-z0-9.-]+",p.hostname) or
        p.path not in ("/apifeed","/wsfeed") or p.query or p.fragment):
        raise NeoError("invalid_feed_url")
    return "wss://"+p.netloc+p.path

def control(frame):
    if not isinstance(frame,str) or len(frame)>MAX_FRAME:raise NeoError("invalid_feed_control")
    try:data=json.loads(frame,object_pairs_hook=unique,parse_constant=reject_constant)
    except (ValueError,RecursionError):raise NeoError("invalid_feed_control") from None
    if not isinstance(data,dict):raise NeoError("invalid_feed_control")
    return data

def dividers(data):
    if data.get("message_code")!=1117 or data.get("format")!="native_batch":
        raise NeoError("invalid_feed_auth")
    exchanges=data.get("exchanges")
    if not isinstance(exchanges,dict):raise NeoError("invalid_feed_auth")
    out={}
    for ex in SEGMENTS.values():
        item=exchanges.get(ex)
        value=item.get("divider") if isinstance(item,dict) else None
        # No assumed default scales for this diagnostic.
        if type(value) is int and 1<=value<=100000000:out[ex]=value
    if not out:raise NeoError("missing_feed_divider")
    return out

def decode(frame,scales,received_at):
    if not isinstance(frame,bytes) or not 0<len(frame)<=MAX_FRAME:raise NeoError("invalid_feed_frame")
    offset=0;result=[];index_tokens={};token_indices={}
    while offset<len(frame):
        if len(frame)-offset<9:raise NeoError("truncated_feed_packet")
        size,code,exchange,level,_,seq,mask=struct.unpack_from("<HHbBBBB",frame,offset)
        if size<9 or offset+size>len(frame):raise NeoError("invalid_feed_packet_size")
        p=frame[offset:offset+size];offset+=size
        if code!=7207:continue
        if size!=87 or mask!=0:raise NeoError("invalid_index_packet")
        ex=EX.get(exchange)
        try:name=p[66:87].split(b"\0",1)[0].decode("utf-8").strip()
        except UnicodeError:raise NeoError("invalid_index_name") from None
        matches=[sym for segment,sym in INDICES if segment==ex and sym.casefold()==name.casefold()]
        if len(matches)!=1:continue
        scale=scales.get(ex)
        if type(scale) is not int or not 1<=scale<=100000000:raise NeoError("missing_feed_divider")
        token=struct.unpack_from("<I",p,9)[0]
        if token==0:raise NeoError("invalid_index_token")
        identity=(ex,matches[0]);key=(ex,token)
        if (identity in index_tokens and index_tokens[identity]!=token or
                key in token_indices and token_indices[key]!=identity):
            raise NeoError("ambiguous_index_identity")
        index_tokens[identity]=token;token_indices[key]=identity
        raw=struct.unpack_from("<i",p,29)[0]
        stamp=struct.unpack_from("<Q",p,33)[0]
        if token==0:raise NeoError("invalid_index_token")
        if raw<=0:raise NeoError("invalid_index_price")
        result.append({"segment":ex,"index":matches[0],"token":str(token),
            "value":str(Decimal(raw)/scale),"exchange_time_raw":str(stamp),
            "received_at":received_at,"freshness":"unverified_exchange_timestamp",
            "execution_eligible":False})
    return result

def run_connection(ws,ucc,sid,deadline,emit,clock=time.monotonic,*,scrips=(),depth=False,on_authenticated=None,record_batch=None,publish_batch=None,check_writer=None):
    ws.send(json.dumps({"user":secret(ucc),"auth":secret(sid),"format":"native_batch",
                         "source":"NEOTRADEAPI","sdk_version":1,"sdk_date":"2026-12-02"}))
    scales=None;count=0
    while clock()<deadline:
        if check_writer is not None:check_writer()
        ws.settimeout(min(5,max(.01,deadline-clock())))
        try:frame=ws.recv()
        except TimeoutError:continue
        received_ns=time.monotonic_ns()
        if frame in ("",None):raise NeoError("feed_disconnected")
        if isinstance(frame,str):
            data=control(frame);code=data.get("message_code")
            if code==1120:raise NeoError("feed_auth_denied")
            if code==1117 and scales is None:
                scales=dividers(data)
                if scrips:
                    if any(ex not in scales for ex,_ in scrips):raise NeoError("missing_feed_divider")
                    event="subscribeDepth" if depth else "subscribeScripsLite"
                    tokens=",".join(ex+"|"+str(token) for ex,token in sorted(scrips))
                else:
                    event="subscribeIndices"
                    tokens=",".join(ex+"|"+sym for ex,sym in INDICES)
                ws.send(json.dumps({"event":event,"inputtoken":tokens,"ack_symbol":True}))
                if on_authenticated is not None:on_authenticated()
            elif code==1117:raise NeoError("unexpected_feed_reauthentication")
            elif code==1109 and data.get("error_code")!=0:raise NeoError("feed_subscription_denied")
        elif scales is not None:
            received=dt.datetime.now(dt.timezone.utc).isoformat()
            if scrips:
                try:rows=decode_scrips(frame,scales,scrips,received,depth=depth)
                except ValueError as e:raise NeoError(str(e)) from None
            else:rows=decode(frame,scales,received)
            if publish_batch is not None and rows:publish_batch(rows,received_ns)
            if record_batch is not None and rows:record_batch(rows)
            for tick in rows:
                emit(tick);count+=1
    if scales is None:raise NeoError("feed_auth_timeout")
    return count


def dedicated_kotak_runner(open_session, *, subscriptions=(), depth=False, seconds=120):
    """Internal adapter for DedicatedFeedRegistry; one bounded read-only attempt.

    A trusted backend must supply an already scoped, authorized session factory
    returning (websocket, ucc, sid). No credentials are accepted from HTTP here.
    The factory must enforce TLS, fixed broker endpoints and bounded timeouts.
    """
    if not callable(open_session) or type(seconds) is not int or not 5<=seconds<=120:
        raise ValueError("invalid dedicated runner")
    scrips=parse_subscriptions(subscriptions) if subscriptions else ()
    if depth and not scrips:raise ValueError("depth requires scrips")

    def runner(context):
        context.check()
        ws,ucc,sid=open_session()
        generation=None
        try:
            context.check()
            def authenticated():
                nonlocal generation
                generation=context.connected()
            run_connection(ws,ucc,sid,time.monotonic()+seconds,lambda _:None,
                           scrips=scrips,depth=depth,on_authenticated=authenticated,
                           publish_batch=lambda rows,received:context.publish(generation,rows,received),
                           check_writer=context.check)
        finally:
            try:context.disconnected(generation)
            finally:ws.close(timeout=1)
    return runner


def main(argv=None):
    import argparse
    import getpass
    import sys
    from kotak_readonly import authenticate
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--confirm-read-only",action="store_true")
    p.add_argument("--seconds",type=int,default=30)
    p.add_argument("--scrip",action="append",default=[],metavar="SEGMENT:TOKEN")
    p.add_argument("--depth",action="store_true")
    p.add_argument("--journal",help="New SQLite capture in existing private 0700 directory")
    p.add_argument("--quiet",action="store_true",help="Suppress per-tick console output")
    a=p.parse_args(argv)
    if not a.confirm_read_only or not 5<=a.seconds<=120:p.error("Explicit read-only confirmation and 5–120 seconds required")
    if a.depth and not a.scrip:p.error("--depth requires --scrip")
    try:scrips=parse_subscriptions(a.scrip) if a.scrip else ()
    except ValueError as e:p.error(str(e))
    journal=None
    cache=LiveTickCache()
    generation=None
    try:
        import requests
        import websocket
        if a.journal:
            journal=AsyncTickWriter(a.journal)
        consumer=getpass.getpass("Kotak Trade API token: ")
        mobile=getpass.getpass("Registered mobile (+91...): ")
        ucc=getpass.getpass("UCC: ")
        mpin=getpass.getpass("MPIN: ")
        totp=getpass.getpass("Current authenticator TOTP: ")
        with requests.Session() as session:
            session.trust_env=False
            url,sid,ucc=authenticate(session,consumer,mobile,ucc,totp,mpin,feed=True)
        url=feed_url(url)
        # No redirected handshake; TLS verification remains enabled.
        websocket.enableTrace(False)
        deadline=time.monotonic()+a.seconds
        count=0;attempts=0
        while time.monotonic()<deadline and attempts<2:
            attempts+=1
            ws=None
            if journal is not None:journal.lifecycle(attempts,"attempt_started")
            try:
                ws=websocket.create_connection(url,timeout=min(5,max(.01,deadline-time.monotonic())),redirect_limit=0)
                def emit(tick):
                    nonlocal count
                    count+=1
                    if not a.quiet:print(json.dumps({"event":"scrip_tick" if scrips else "index_tick",**tick}),flush=True)
                def authenticated():
                    nonlocal generation
                    generation=cache.start()
                    if journal is not None:journal.lifecycle(attempts,"authenticated")
                run_connection(ws,ucc,sid,deadline,emit,scrips=scrips,depth=a.depth,
                               on_authenticated=authenticated,
                               publish_batch=lambda rows,received:cache.publish(generation,rows,received),
                               record_batch=journal.ticks if journal else None,
                               check_writer=journal.check if journal else None)
                break
            except (websocket.WebSocketTimeoutException,websocket.WebSocketConnectionClosedException,TimeoutError,OSError):
                cache.disconnect(generation)
                print(json.dumps({"event":"feed_connection_lost","attempt":attempts}),flush=True)
                if attempts<2 and time.monotonic()+2<deadline:time.sleep(2)
                else:break
            except NeoError as exc:
                cache.disconnect(generation)
                if str(exc)!="feed_disconnected":raise
                print(json.dumps({"event":"feed_connection_lost","attempt":attempts}),flush=True)
                if attempts<2 and time.monotonic()+2<deadline:time.sleep(2)
                else:break
            finally:
                cache.disconnect(generation)
                if ws is not None:
                    try:ws.close(timeout=1)
                    except Exception:pass
                if journal is not None:journal.lifecycle(attempts,"attempt_ended")
        if journal is not None and attempts:journal.finish(attempts)
        print(json.dumps({"event":"probe_finished","ticks":count,"attempts":attempts,
                          "latency":cache.metrics(),
                          "capture":journal.metrics() if journal else None,
                          "live_orders_enabled":False,"execution_eligible":False}))
        return 0 if count else 1
    except (NeoError,WriterError) as exc:
        print(json.dumps({"error":str(exc),"capture":journal.metrics() if journal else None,"live_orders_enabled":False}),file=sys.stderr)
    except Exception:
        print(json.dumps({"error":"feed_probe_failed","live_orders_enabled":False}),file=sys.stderr)
    finally:
        if journal is not None:journal.close()
    return 1

if __name__=="__main__":raise SystemExit(main())
