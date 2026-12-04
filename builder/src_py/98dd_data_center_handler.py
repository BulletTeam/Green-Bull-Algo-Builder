# Restrict the market-data control surface to the local browser, and POST only.
class DataCenterRequestHandler(BuilderRequestHandler):
    def do_GET(self):
        if self.path != '/api/data-center/status':
            return super().do_GET()
        if not dc_local_request(self.client_address[0], self.headers.get('Host', '')):
            return self._json({'error': 'localhost only'}, 403)
        return self._json(dc_summary(dc_home()))

    def do_POST(self):
        if self.path != '/api/data-center/control':
            return super().do_POST()
        if not dc_local_request(self.client_address[0], self.headers.get('Host', ''), self.headers.get('Origin'), True):
            return self._json({'error': 'same-origin localhost only'}, 403)
        try:
            size = int(self.headers.get('Content-Length', 0))
            if not 0 < size <= 256 or self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                return self._json({'error': 'invalid request'}, 400)
            body = _dc_json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError('invalid body')
            result = dc_control(dc_home(), DATA.get('backend') or _DCPath(__file__).resolve().parent.parent/'backend', body.get('action'))
            return self._json(result)
        except (ValueError, OSError) as exc:
            return self._json({'error': str(exc)[:200]}, 400)
