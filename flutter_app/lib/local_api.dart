import 'dart:convert';
import 'dart:io';

const _maxLocalResponseBytes = 2 * 1024 * 1024;
const _localDeadline = Duration(seconds: 35);

/// Only the device's fixed loopback market service; never a broker or remote
/// URL. Bound the complete response, including slow streams, before decoding.
Future<Map<String, dynamic>> localRequest(bool update) async {
  final client = HttpClient()
    ..connectionTimeout = const Duration(seconds: 4)
    ..findProxy = (_) => 'DIRECT';
  Future<Map<String, dynamic>> perform() async {
    final uri = Uri.http('127.0.0.1:8000', update ? '/update' : '/status');
    final request = await client.openUrl(update ? 'POST' : 'GET', uri);
    request.followRedirects = false;
    request.headers.set(HttpHeaders.acceptHeader, 'application/json');
    final response = await request.close();
    if (response.statusCode != HttpStatus.ok) {
      throw const HttpException('Local service request failed');
    }
    if (response.contentLength > _maxLocalResponseBytes) {
      throw const HttpException('Local response too large');
    }
    final bytes = <int>[];
    await for (final chunk in response) {
      if (chunk.length > _maxLocalResponseBytes - bytes.length) {
        throw const HttpException('Local response too large');
      }
      bytes.addAll(chunk);
    }
    final dynamic decoded;
    try {
      decoded = jsonDecode(utf8.decode(bytes));
    } on FormatException {
      throw const HttpException('Invalid local response');
    }
    if (decoded is! Map<String, dynamic>) {
      throw const HttpException('Invalid local response');
    }
    if (decoded.containsKey('error') && decoded['error'] != null) {
      throw const HttpException('Local service reported failure');
    }
    return decoded;
  }

  try {
    return await perform().timeout(_localDeadline);
  } finally {
    client.close(force: true);
  }
}
