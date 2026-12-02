import 'package:flutter/services.dart';

const _channel = MethodChannel('app.greenbull/builder');

Future<void> openLocalBuilder() => _channel.invokeMethod<void>('open');

Future<void> openPrivateDesk() => _channel.invokeMethod<void>('openDesk');
