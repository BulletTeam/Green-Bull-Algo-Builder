# The existing Profile Hub has no login. Keep credentials on the local origin.
class BrokerRequestHandler(DataCenterRequestHandler):
    def do_GET(self):
        path=_dc_urlsplit(self.path).path
        if path.startswith('/api/profile/'):
            if not dc_local_request(self.client_address[0],self.headers.get('Host','')):
                return self._json({'error':'localhost only'},403)
            if path not in ('/api/profile/get','/api/profile/list','/api/profile/backup'):
                return self._json({'error':'POST required'},405)
        return super().do_GET()

    def do_POST(self):
        path=_dc_urlsplit(self.path).path
        if path.startswith('/api/profile/'):
            if not dc_local_request(self.client_address[0],self.headers.get('Host',''),self.headers.get('Origin'),True):
                return self._json({'error':'same-origin localhost only'},403)
        if path not in ('/api/profile/data-broker-activate','/api/profile/data-broker-test','/api/profile/data-broker-disable'):
            return super().do_POST()
        try:
            size=int(self.headers.get('Content-Length',0))
            if not 0<size<=256 or self.headers.get('Content-Type','').split(';')[0]!='application/json':
                return self._json({'error':'invalid request'},400)
            body=_dc_json.loads(self.rfile.read(size))
            if not isinstance(body,dict): raise ValueError('invalid request')
            return self._json(profile_api(path.rsplit('/',1)[-1],body,get_current_user(self)))
        except Exception:
            return self._json({'error':'Broker operation failed; check profile and local storage'},400)
