import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:green_bull/main.dart';

Future<void> acknowledgeRisk(WidgetTester tester) async {
  await tester.pumpAndSettle();
  final acknowledgement = find.byKey(const Key('acknowledgeRisk'));
  expect(acknowledgement, findsOneWidget);
  await tester.ensureVisible(acknowledgement);
  await tester.tap(acknowledgement);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('offline VPS Desk retries without opening local Builder', (tester) async {
    var desk = 0;
    var builder = 0;
    await tester.pumpWidget(GreenBullApp(
      vpsDesk: true,
      request: (_) async => throw StateError('unexpected local request'),
      openBuilder: () async { builder++; },
      openDesk: () async { desk++; throw StateError('offline'); },
    ));
    await acknowledgeRisk(tester);
    expect(find.text('VPS ডেস্ক খোলা যায়নি।'), findsOneWidget);
    expect(desk, 1);
    expect(builder, 0);
    await tester.tap(find.byKey(const Key('openVpsDesk')));
    await tester.pumpAndSettle();
    expect(desk, 2);
    expect(builder, 0);
  });
  testWidgets('VPS build opens only the signed-in Desk after risk acknowledgement', (tester) async {
    var desk = 0;
    var localCalls = 0;
    await tester.pumpWidget(GreenBullApp(
      vpsDesk: true,
      request: (_) async { localCalls++; return <String, dynamic>{}; },
      openBuilder: () async { localCalls++; },
      openDesk: () async { desk++; },
    ));
    await tester.pumpAndSettle();
    expect(desk, 0);
    expect(localCalls, 0);
    await acknowledgeRisk(tester);
    expect(desk, 1);
    expect(localCalls, 0);
    expect(find.byKey(const Key('openVpsDesk')), findsOneWidget);
    expect(find.byKey(const Key('openLocalBuilder')), findsNothing);
    await tester.pumpAndSettle();
    expect(desk, 1);
  });

  testWidgets('VPS notification permission or schedule changes require a post-risk user action', (tester) async {
    var stateCalls = 0;
    var enableCalls = 0;
    var disableCalls = 0;
    var deskCalls = 0;
    await tester.pumpWidget(GreenBullApp(
      vpsDesk: true,
      request: (_) async => throw StateError('unexpected local request'),
      openBuilder: () async => throw StateError('unexpected local Builder'),
      openDesk: () async { deskCalls++; },
      notices: NoticeControls(
        state: () async {
          if (++stateCalls == 1) throw StateError('unavailable');
          return {'permission': 'granted', 'scheduled': false, 'system_enabled': true};
        },
        enable: () async {
          enableCalls++;
          return {'permission': 'granted', 'scheduled': true, 'system_enabled': true};
        },
        disable: () async {
          disableCalls++;
          return {'permission': 'granted', 'scheduled': false, 'system_enabled': true};
        },
      ),
    ));
    await tester.pumpAndSettle();
    expect([stateCalls, enableCalls, disableCalls, deskCalls], [0, 0, 0, 0]);
    expect(find.byKey(const Key('toggleNotices')), findsNothing);
    await acknowledgeRisk(tester);
    expect([stateCalls, enableCalls, disableCalls, deskCalls], [1, 0, 0, 1]);
    final toggle = find.byKey(const Key('toggleNotices'));
    expect(find.text('নোটিফিকেশন অবস্থা জানা যায়নি।'), findsOneWidget);
    await tester.ensureVisible(toggle);
    await tester.tap(toggle);
    await tester.pumpAndSettle();
    expect([stateCalls, enableCalls, disableCalls, deskCalls], [2, 0, 0, 1]);
    await tester.tap(toggle);
    await tester.pumpAndSettle();
    expect([stateCalls, enableCalls, disableCalls, deskCalls], [2, 1, 0, 1]);
    expect(find.text('নোটিফিকেশন বন্ধ করুন'), findsOneWidget);
    await tester.tap(toggle);
    await tester.pumpAndSettle();
    expect([stateCalls, enableCalls, disableCalls, deskCalls], [2, 1, 1, 1]);
    expect(find.text('নোটিফিকেশন চালু করুন'), findsOneWidget);
  });

  test('notification status never promises delivery from schedule alone', () {
    expect(noticeStatusText({'permission': 'granted', 'scheduled': true}),
        'নোটিফিকেশন অবস্থা জানা যায়নি।');
    expect(noticeStatusText({'permission': 'denied', 'scheduled': true, 'system_enabled': false}),
        contains('অনুমতি দেওয়া হয়নি'));
    expect(noticeStatusText({'permission': 'not_required', 'scheduled': true, 'system_enabled': false}),
        contains('Android Settings'));
    expect(noticeStatusText({'permission': 'granted', 'scheduled': true, 'system_enabled': true}),
        contains('ডেলিভারি নির্ভর করে'));
  });

  testWidgets('system-blocked unscheduled notification button only refreshes until system is enabled', (tester) async {
    var globalEnabled = false;
    var stateCalls = 0;
    var enableCalls = 0;
    var disableCalls = 0;
    await tester.pumpWidget(GreenBullApp(
      vpsDesk: true,
      openDesk: () async {},
      notices: NoticeControls(
        state: () async {
          stateCalls++;
          return {'permission': 'not_required', 'scheduled': false, 'system_enabled': globalEnabled};
        },
        enable: () async {
          enableCalls++;
          return {'permission': 'not_required', 'scheduled': true, 'system_enabled': globalEnabled};
        },
        disable: () async {
          disableCalls++;
          return {'permission': 'not_required', 'scheduled': false, 'system_enabled': globalEnabled};
        },
      ),
    ));
    await acknowledgeRisk(tester);
    final toggle = find.byKey(const Key('toggleNotices'));
    await tester.ensureVisible(toggle);
    expect(find.text('নোটিফিকেশন বন্ধ: Android Settings থেকে এই অ্যাপের নোটিফিকেশন চালু করুন।'), findsOneWidget);
    expect(find.text('নোটিফিকেশনের অবস্থা যাচাই করুন'), findsOneWidget);
    await tester.tap(toggle);
    await tester.pumpAndSettle();
    expect([stateCalls, enableCalls, disableCalls], [2, 0, 0]);
    globalEnabled = true;
    await tester.tap(toggle);
    await tester.pumpAndSettle();
    expect([stateCalls, enableCalls, disableCalls], [3, 0, 0]);
    expect(find.text('নোটিফিকেশন চালু করুন'), findsOneWidget);
    await tester.tap(toggle);
    await tester.pumpAndSettle();
    expect([stateCalls, enableCalls, disableCalls], [3, 1, 0]);
    expect(find.text('নোটিফিকেশন বন্ধ করুন'), findsOneWidget);
  });

  testWidgets('resume refresh reports a system-blocked schedule and still allows explicit cancellation', (tester) async {
    var globalEnabled = true;
    var enableCalls = 0;
    var disableCalls = 0;
    await tester.pumpWidget(GreenBullApp(
      vpsDesk: true,
      openDesk: () async {},
      notices: NoticeControls(
        state: () async => {'permission': 'granted', 'scheduled': true, 'system_enabled': globalEnabled},
        enable: () async { enableCalls++; return {}; },
        disable: () async {
          disableCalls++;
          return {'permission': 'granted', 'scheduled': false, 'system_enabled': globalEnabled};
        },
      ),
    ));
    await acknowledgeRisk(tester);
    expect(find.textContaining('ডেলিভারি নির্ভর করে'), findsOneWidget);
    globalEnabled = false;
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pumpAndSettle();
    expect(find.text('নোটিফিকেশন বন্ধ: Android Settings থেকে এই অ্যাপের নোটিফিকেশন চালু করুন।'), findsOneWidget);
    final toggle = find.byKey(const Key('toggleNotices'));
    await tester.ensureVisible(toggle);
    expect(find.text('নোটিফিকেশন বন্ধ করুন'), findsOneWidget);
    expect([enableCalls, disableCalls], [0, 0]);
    await tester.tap(toggle);
    await tester.pumpAndSettle();
    expect([enableCalls, disableCalls], [0, 1]);
    expect(find.text('নোটিফিকেশনের অবস্থা যাচাই করুন'), findsOneWidget);
  });

  testWidgets('VPS Desk start failure offers retry without a local fallback', (tester) async {
    var desk = 0;
    await tester.pumpWidget(GreenBullApp(
      vpsDesk: true,
      openDesk: () async {
        if (++desk == 1) throw StateError('offline');
      },
    ));
    await acknowledgeRisk(tester);
    expect(find.text('VPS ডেস্ক খোলা যায়নি।'), findsOneWidget);
    await tester.tap(find.byKey(const Key('openVpsDesk')));
    await tester.pumpAndSettle();
    expect(desk, 2);
    expect(find.text('VPS ডেস্ক খোলা যায়নি।'), findsNothing);
    expect(find.byKey(const Key('checkArchive')), findsNothing);
  });

  testWidgets('fresh launch requires versioned risk acknowledgement without server effects', (tester) async {
    final calls = <bool>[];
    var launches = 0;
    GreenBullApp app() => GreenBullApp(
      request: (update) async {
        calls.add(update);
        return {'spot': <String, dynamic>{}, 'update': {'running': false}};
      },
      openBuilder: () async { launches++; },
      openDesk: () async { launches++; },
    );
    await tester.pumpWidget(app());
    await tester.pumpAndSettle();
    expect(find.text('Market Risk Disclaimer'), findsOneWidget);
    expect(find.textContaining(launchDisclaimerVersion), findsOneWidget);
    expect(find.textContaining('No returns are guaranteed'), findsOneWidget);
    expect(find.text('Secure Private Desk'), findsNothing);
    expect(calls, isEmpty);
    await tester.tapAt(const Offset(1, 1));
    await tester.pumpAndSettle();
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('acknowledgeRisk')), findsOneWidget);
    expect(calls, isEmpty);
    await acknowledgeRisk(tester);
    expect(calls, [false]);
    expect(launches, 0);
    expect(find.text('Secure Private Desk'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpAndSettle();
    await tester.pumpWidget(app());
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('acknowledgeRisk')), findsOneWidget);
    expect(find.text('Secure Private Desk'), findsNothing);
    expect(calls, [false]);
    expect(launches, 0);
  });

  testWidgets('Private Desk launch is separate from Builder and market requests', (tester) async {
    var desk = 0;
    var builder = 0;
    final calls = <bool>[];
    await tester.pumpWidget(GreenBullApp(
      request: (update) async {
        calls.add(update);
        return {'spot': <String, dynamic>{}, 'update': {'running': false}};
      },
      openBuilder: () async { builder++; },
      openDesk: () async { desk++; },
    ));
    await acknowledgeRisk(tester);
    await tester.ensureVisible(find.text('Secure Private Desk'));
    await tester.tap(find.text('Secure Private Desk'));
    await tester.pumpAndSettle();
    expect(desk, 1);
    expect(builder, 0);
    expect(calls, [false]);
  });
  testWidgets('Private Desk launch failure is visible', (tester) async {
    await tester.pumpWidget(GreenBullApp(
      request: (_) async => {'spot': <String, dynamic>{}, 'update': {'running': false}},
      openDesk: () async => throw StateError('no browser'),
    ));
    await acknowledgeRisk(tester);
    await tester.ensureVisible(find.text('Secure Private Desk'));
    await tester.tap(find.text('Secure Private Desk'));
    await tester.pumpAndSettle();
    expect(find.text('Private Desk খোলা যায়নি।'), findsOneWidget);
  });
  testWidgets('Builder button opens local workspace without updating data', (tester) async {
    var launches = 0;
    final calls = <bool>[];
    await tester.pumpWidget(GreenBullApp(
      request: (update) async {
        calls.add(update);
        return {'spot': <String, dynamic>{}, 'update': {'running': false}};
      },
      openBuilder: () async { launches++; },
    ));
    await acknowledgeRisk(tester);
    await tester.tap(find.text('Algo Builder খুলুন'));
    await tester.pumpAndSettle();
    expect(launches, 1);
    expect(calls, [false]);
  });
  testWidgets('Builder launch failure is reported', (tester) async {
    await tester.pumpWidget(GreenBullApp(
      request: (_) async => {'spot': <String, dynamic>{}, 'update': {'running': false}},
      openBuilder: () async => throw StateError('offline'),
    ));
    await acknowledgeRisk(tester);
    await tester.tap(find.text('Algo Builder খুলুন'));
    await tester.pumpAndSettle();
    expect(find.text('Builder খোলা যায়নি।'), findsOneWidget);
  });
  testWidgets('reads local status before offering an update', (tester) async {
    final calls = <bool>[];
    await tester.pumpWidget(
      GreenBullApp(
        request: (update) async {
          calls.add(update);
          return {
            'spot': {
              'N50': {'bars': 42},
            },
            'update': {'running': calls.contains(true)},
          };
        },
      ),
    );
    await acknowledgeRisk(tester);
    await tester.scrollUntilVisible(find.byKey(const Key('updateArchive')), 175);
    expect(find.text('42 বার'), findsOneWidget);
    expect(calls, [false]);
    final update = find.byKey(const Key('updateArchive'));
    await tester.ensureVisible(update);
    await tester.pumpAndSettle();
    expect(update.hitTestable(), findsOneWidget);
    await tester.tap(update);
    await tester.pumpAndSettle();
    expect(calls, [false, true, false]);
    expect(
      tester.widget<OutlinedButton>(find.byKey(const Key('updateArchive'))).onPressed,
      isNull,
    );
  });
  testWidgets('offline status offers retry', (tester) async {
    await tester.pumpWidget(
      GreenBullApp(request: (_) async => throw StateError('offline')),
    );
    await acknowledgeRisk(tester);
    await tester.scrollUntilVisible(find.byKey(const Key('checkArchive')), 175);
    expect(find.textContaining('Termux'), findsOneWidget);
    expect(find.text('অবস্থা দেখুন'), findsOneWidget);
  });


  testWidgets('360 and 390 widths keep the Desk action visible and archive usable', (tester) async {
    for (final width in [360.0, 390.0]) {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = Size(width, 760);
      tester.platformDispatcher.platformBrightnessTestValue =
          width == 360 ? Brightness.light : Brightness.dark;
      tester.platformDispatcher.textScaleFactorTestValue = 1.35;
      final calls = <bool>[];
      await tester.pumpWidget(GreenBullApp(
        key: ValueKey(width),
        request: (update) async {
          calls.add(update);
          return {'spot': {'BANKNIFTY': {'bars': 375, 'last_day': '2026-12-08'}},
                  'update': {'running': false}};
        },
        notices: NoticeControls(state: () async => {'permission': 'denied', 'scheduled': false, 'system_enabled': false}),
      ));
      await acknowledgeRisk(tester);
      final desk = find.byKey(const Key('openSecureDesk'));
      expect(desk.hitTestable(), findsOneWidget);
      expect(tester.getSize(desk).height, greaterThanOrEqualTo(48));
      expect(tester.getTopLeft(desk).dx, greaterThanOrEqualTo(0));
      expect(tester.getBottomRight(desk).dx, lessThanOrEqualTo(width));
      expect(Theme.of(tester.element(desk)).brightness, Brightness.dark);
      await tester.scrollUntilVisible(find.byKey(const Key('checkArchive')), 200);
      expect(find.text('শেষ সংরক্ষিত দিন: 2026-12-08'), findsOneWidget);
      expect(find.textContaining('বাজারের বর্তমান দাম নয়'), findsOneWidget);
      expect(tester.takeException(), isNull);
      expect(calls, [false]);
    }
    tester.view.resetPhysicalSize();
    tester.view.resetDevicePixelRatio();
    tester.platformDispatcher.clearPlatformBrightnessTestValue();
    tester.platformDispatcher.clearTextScaleFactorTestValue();
  });

  testWidgets('refresh preserves the prior archive as unverified, never fabricated', (tester) async {
    var calls = 0;
    final retry = Completer<Map<String, dynamic>>();
    await tester.pumpWidget(GreenBullApp(
      request: (_) async {
        if (++calls == 1) {
          return {'spot': {'N50': {'bars': 42}}, 'update': {'running': false}};
        }
        return retry.future;
      },
    ));
    await acknowledgeRisk(tester);
    final check = find.byKey(const Key('checkArchive'));
    await tester.scrollUntilVisible(check, 175);
    await tester.ensureVisible(check);
    await tester.pumpAndSettle();
    expect(check.hitTestable(), findsOneWidget);
    await tester.tap(check);
    await tester.pump();
    expect(find.text('আর্কাইভ যাচাই চলছে'), findsOneWidget);
    expect(find.text('42 বার'), findsOneWidget);
    expect(tester.widget<OutlinedButton>(check).onPressed, isNull);
    retry.completeError(StateError('offline'));
    await tester.pumpAndSettle();
    expect(find.text('আগের হিসাব · যাচাই হয়নি'), findsOneWidget);
    expect(find.text('42 বার'), findsOneWidget);
    expect(tester.widget<OutlinedButton>(check).onPressed, isNotNull);
  });

  testWidgets('empty inventory is distinct from offline or missing data', (tester) async {
    await tester.pumpWidget(GreenBullApp(
      request: (_) async => {'spot': {'N50': {'bars': 0}}, 'update': {'running': false}},
    ));
    await acknowledgeRisk(tester);
    await tester.scrollUntilVisible(find.byKey(const Key('checkArchive')), 175);
    expect(find.text('সংরক্ষিত বার নেই'), findsOneWidget);
    expect(find.text('0 বার'), findsOneWidget);
    expect(find.text('আর্কাইভের অবস্থা জানা যায়নি'), findsNothing);
  });
}
