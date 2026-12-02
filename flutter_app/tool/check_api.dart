import 'dart:io';

import '../lib/local_api.dart';

Future<void> main() async {
  final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 8000);
  final calls = <String>[];
  server.listen((request) async {
    calls.add('${request.method} ${request.uri.path}');
    if (calls.length == 3) {
      request.response.statusCode = HttpStatus.temporaryRedirect;
      request.response.headers.set('location', '/unexpected');
    } else {
      request.response.write('{"ok":true}');
    }
    await request.response.close();
  });
  try {
    for (final update in [false, true]) {
      if ((await localRequest(update))['ok'] != true) {
        throw StateError('Unexpected response');
      }
    }
    try {
      await localRequest(false);
      throw StateError('Redirect accepted');
    } on HttpException {
      if (calls.join(',') != 'GET /status,POST /update,GET /status') {
        throw StateError('Unexpected requests: $calls');
      }
    }
  } finally {
    await server.close(force: true);
  }
}
