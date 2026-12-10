import 'dart:convert';
import 'dart:io';

Future<Map<String, dynamic>> localRequest(bool update) async {
  final client = HttpClient()..connectionTimeout = const Duration(seconds: 4);
  try {
    final uri = Uri.http('127.0.0.1:8000', update ? '/update' : '/status');
    final request = await client.openUrl(update ? 'POST' : 'GET', uri);
    request.followRedirects = false;
    final response = await request.close().timeout(const Duration(seconds: 30));
    if (response.statusCode != 200) throw const HttpException('Server error');
    final text = await utf8.decoder
        .bind(response)
        .join()
        .timeout(const Duration(seconds: 10));
    if (text.length > 1000000) throw const HttpException('Response too large');
    return jsonDecode(text) as Map<String, dynamic>;
  } finally {
    client.close(force: true);
  }
}
