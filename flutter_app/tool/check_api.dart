import 'dart:io';

import '../lib/local_api.dart';

Future<void> main() async {
  final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 8000);
  final calls = <String>[];
  server.listen((request) async {
    calls.add('${request.method} ${request.uri.path}');
    final response = request.response;
    try {
      switch (calls.length) {
        case 3:
          response.statusCode = HttpStatus.temporaryRedirect;
          response.headers.set('location', '/unexpected');
          break;
        case 4:
          response.write('[]');
          break;
        case 5:
          response.write('{"error":"private fixture"}');
          break;
        case 6:
          response.write('not json');
          break;
        case 7:
          response.contentLength = 3 * 1024 * 1024;
          // A declared oversized body must fail before being read.
          response.add(List<int>.filled(3 * 1024 * 1024, 65));
          break;
        default:
          response.write('{"ok":true}');
      }
      await response.close();
    } on Exception {
      // The bounded client is allowed to close an oversized response early.
    }
  });
  Future<void> mustReject() async {
    try {
      await localRequest(false);
      throw StateError('Invalid response accepted');
    } on HttpException catch (e) {
      if (e.message.contains('private fixture')) {
        throw StateError('Raw server error leaked');
      }
    }
  }

  try {
    for (final update in [false, true]) {
      if ((await localRequest(update))['ok'] != true) {
        throw StateError('Unexpected response');
      }
    }
    for (var i = 0; i < 5; i++) {
      await mustReject();
    }
    if (calls.length != 7 || calls[0] != 'GET /status' ||
        calls[1] != 'POST /update' ||
        calls.skip(2).any((call) => call != 'GET /status')) {
      throw StateError('Unexpected requests: $calls');
    }
  } finally {
    await server.close(force: true);
  }
}
