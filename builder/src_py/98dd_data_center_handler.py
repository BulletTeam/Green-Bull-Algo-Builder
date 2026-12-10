# The legacy Builder has no authenticated owner identity.
# Keep this boundary closed even for same-origin localhost requests.
class DataCenterRequestHandler(BuilderRequestHandler):
    def do_GET(self):
        if self.path.split('?', 1)[0].rstrip('/') == '/api/data-center' or self.path.startswith('/api/data-center/'):
            return self._json(dc_legacy_denial(), 403)
        return super().do_GET()

    def do_POST(self):
        if self.path.split('?', 1)[0].rstrip('/') == '/api/data-center' or self.path.startswith('/api/data-center/'):
            return self._json(dc_legacy_denial(), 403)
        return super().do_POST()
