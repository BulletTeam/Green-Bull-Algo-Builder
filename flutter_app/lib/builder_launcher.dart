import 'package:flutter/services.dart';

const _channel = MethodChannel('app.greenbull/builder');

Future<void> openLocalBuilder() => _channel.invokeMethod<void>('open');

Future<void> openPrivateDesk() => _channel.invokeMethod<void>('openDesk');

/// Android notification state: {permission: granted|denied|not_required, scheduled: bool}.
Future<Map<String, dynamic>> notificationState() => _notice('notificationState');

Future<Map<String, dynamic>> enableNotifications() => _notice('enableNotifications');

Future<Map<String, dynamic>> disableNotifications() => _notice('disableNotifications');

Future<Map<String, dynamic>> _notice(String method) async {
  final raw = await _channel.invokeMapMethod<String, dynamic>(method);
  return raw ?? <String, dynamic>{'permission': 'denied', 'scheduled': false};
}
