# Extend the existing Profile Hub; no second credential store.
import tempfile as _bc_temp
import os as _bc_os
from pathlib import Path as _BCPath

SECRET_FIELDS.update({'analytics_token','session_token','refresh_token','feed_token','session_id'})
_bc_defaults = default_profile_parts
_bc_profile_api = profile_api
_BC_LOCK = threading.RLock()
_BC_BROKERS = ('upstox','dhan','angel','kotak','fyers','breeze','shoonya')
_BC_FIELDS = {'upstox':'analytics_token','dhan':'access_token'}


def default_profile_parts():
    p = _bc_defaults()
    b = p['brokers']
    b['upstox']['analytics_token'] = ''
    b['angel'].update(refresh_token='',feed_token='')
    b['kotak']['session_id'] = ''
    b['fyers'] = dict(app_id='',api_secret='',access_token='',refresh_token='',updated_at='')
    b['breeze'] = dict(api_key='',api_secret='',session_token='',updated_at='')
    b['shoonya'] = dict(user_id='',vendor_code='',api_key='',token='',updated_at='')
    return p


def bc_token_write(home, broker, token):
    if broker not in _BC_FIELDS: raise ValueError('Unsupported data adapter')
    home = _BCPath(home).resolve()
    home.mkdir(parents=True, exist_ok=True)
    path = home/(broker+'_token.txt' if broker=='upstox' else 'dhan_access_token.txt')
    if not token:
        path.unlink(missing_ok=True)
        return
    if not isinstance(token,str) or len(token)>16384 or any(ord(c)<32 or ord(c)==127 for c in token):
        raise ValueError('Invalid token format')
    fd,tmp = _bc_temp.mkstemp(prefix='.broker-token-',dir=home)
    try:
        with _bc_os.fdopen(fd,'w',encoding='utf-8') as f:
            f.write(token); f.flush(); _bc_os.fsync(f.fileno())
        _bc_os.replace(tmp,path)
    finally:
        _BCPath(tmp).unlink(missing_ok=True)


def sync_token_file(token):
    # Existing Upstox save path now writes atomically with private permissions.
    try:
        bc_token_write(dc_home(),'upstox',token)
        return True
    except (OSError,ValueError):
        raise ValueError('Profile saved; data token sync failed. Retry Use for Data Engine.') from None


def bc_activate(uid, broker):
    if broker not in _BC_FIELDS: return {'ok':False,'status':'adapter_pending'}
    p = STORE.get_profile_secret(uid)['brokers'].get(broker,{})
    token = (p.get(_BC_FIELDS[broker]) or p.get('access_token') or '').strip()
    if not token: return {'ok':False,'status':'token_missing'}
    bc_token_write(dc_home(),broker,token)
    return {'ok':True,'status':'saved_for_data_engine'}


def bc_test(uid, broker):
    if broker not in _BC_FIELDS: return {'ok':False,'status':'adapter_pending'}
    p = STORE.get_profile_secret(uid)['brokers'].get(broker,{})
    token = (p.get(_BC_FIELDS[broker]) or p.get('access_token') or '').strip()
    if not token: return {'ok':False,'status':'token_missing'}
    # Pass the token via stdin, never argv, logs, or response. Fixed script and endpoint.
    script = _BCPath(DATA.get('backend') or _BCPath(__file__).resolve().parent.parent/'backend')/'broker_profile_probe.py'
    if not script.is_file(): return {'ok':False,'status':'probe_unavailable'}
    try:
        r = _dc_sub.run([_dc_sys.executable,str(script),broker],input=token,text=True,
                        stdout=_dc_sub.PIPE,stderr=_dc_sub.DEVNULL,timeout=45,check=False)
        status = r.stdout.strip()
        if status.startswith('ok:') and status[3:].isdigit() and len(status)<20:
            return {'ok':True,'status':status}
        if status.startswith('http_') and len(status)==8 and status[5:].isdigit():
            return {'ok':False,'status':status}
        return {'ok':False,'status':status if status in ('empty','invalid_response','probe_failed') else 'probe_failed'}
    except (OSError,_dc_sub.TimeoutExpired): return {'ok':False,'status':'probe_failed'}


def profile_api(path,body,uid):
    if path in ('data-broker-activate','data-broker-test','data-broker-disable'):
        broker=body.get('broker')
        if not isinstance(broker,str) or broker not in _BC_BROKERS: raise ValueError('Unknown broker')
        if path=='data-broker-test': return bc_test(uid,broker)
        with _BC_LOCK:
            if path=='data-broker-disable':
                if broker not in _BC_FIELDS: return {'ok':False,'status':'adapter_pending'}
                bc_token_write(dc_home(),broker,'')
                return {'ok':True,'status':'local_data_token_removed'}
            return bc_activate(uid,broker)
    if path=='save':
        with _BC_LOCK:
            return _bc_profile_api(path,body,uid)
    return _bc_profile_api(path,body,uid)
