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

Future<void> openDiagnostics(WidgetTester tester) async {
  await acknowledgeRisk(tester);
  await tester.tap(find.text('Local diagnostics / offline Builder'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('fresh launch gates authenticated workspace without market or builder calls', (tester) async {
    final calls = <bool>[];
    var desk = 0;
    var builder = 0;
    GreenBullApp app() => GreenBullApp(
      request: (update) async {
        calls.add(update);
        return {'spot': <String, dynamic>{}, 'update': {'running': false}};
      },
      openBuilder: () async { builder++; },
      openDesk: () async { desk++; },
    );
    await tester.pumpWidget(app());
    await tester.pumpAndSettle();
    expect(find.text('Market Risk Disclaimer'), findsOneWidget);
    expect(find.textContaining(launchDisclaimerVersion), findsOneWidget);
    expect(find.textContaining('No returns are guaranteed'), findsOneWidget);
    expect(find.text('Open Green Bull'), findsNothing);
    await tester.tapAt(const Offset(1, 1));
    await tester.pumpAndSettle();
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('acknowledgeRisk')), findsOneWidget);
    expect(calls, isEmpty);
    expect(desk, 0);
    expect(builder, 0);
    await acknowledgeRisk(tester);
    expect(desk, 1);
    expect(builder, 0);
    expect(calls, isEmpty);
    expect(find.text('Open Green Bull'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpAndSettle();
    await tester.pumpWidget(app());
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('acknowledgeRisk')), findsOneWidget);
    expect(desk, 1);
    expect(calls, isEmpty);
  });

  testWidgets('failed authenticated launch does not silently open local Builder', (tester) async {
    var desk = 0;
    var builder = 0;
    await tester.pumpWidget(GreenBullApp(
      request: (_) async => throw StateError('unexpected market request'),
      openBuilder: () async { builder++; },
      openDesk: () async { desk++; throw StateError('offline'); },
    ));
    await acknowledgeRisk(tester);
    expect(find.text('Private Desk খোলা যায়নি।'), findsOneWidget);
    expect(desk, 1);
    expect(builder, 0);
    await tester.tap(find.text('Open Green Bull'));
    await tester.pumpAndSettle();
    expect(desk, 2);
    expect(builder, 0);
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
    await openDiagnostics(tester);
    await tester.ensureVisible(find.text('Secure Private Desk'));
    await tester.tap(find.text('Secure Private Desk'));
    await tester.pumpAndSettle();
    expect(desk, 2);
    expect(builder, 0);
    expect(calls, [false]);
  });
  testWidgets('Private Desk launch failure is visible', (tester) async {
    await tester.pumpWidget(GreenBullApp(
      request: (_) async => {'spot': <String, dynamic>{}, 'update': {'running': false}},
      openDesk: () async => throw StateError('no browser'),
    ));
    await openDiagnostics(tester);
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
      openDesk: () async {},
    ));
    await openDiagnostics(tester);
    await tester.tap(find.text('Algo Builder খুলুন'));
    await tester.pumpAndSettle();
    expect(launches, 1);
    expect(calls, [false]);
  });
  testWidgets('Builder launch failure is reported', (tester) async {
    await tester.pumpWidget(GreenBullApp(
      request: (_) async => {'spot': <String, dynamic>{}, 'update': {'running': false}},
      openBuilder: () async => throw StateError('offline'),
      openDesk: () async {},
    ));
    await openDiagnostics(tester);
    await tester.tap(find.text('Algo Builder খুলুন'));
    await tester.pumpAndSettle();
    expect(find.text('Builder খোলা যায়নি।'), findsOneWidget);
  });
  testWidgets('reads local status before offering an update', (tester) async {
    final calls = <bool>[];
    await tester.pumpWidget(
      GreenBullApp(
        openDesk: () async {},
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
    await openDiagnostics(tester);
    expect(find.text('42 বার'), findsOneWidget);
    expect(calls, [false]);
    await tester.tap(find.text('ডেটা আপডেট'));
    await tester.pumpAndSettle();
    expect(calls, [false, true, false]);
    expect(
      tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,
      isNull,
    );
  });
  testWidgets('offline status offers retry', (tester) async {
    await tester.pumpWidget(
      GreenBullApp(request: (_) async => throw StateError('offline'), openDesk: () async {}),
    );
    await openDiagnostics(tester);
    expect(find.textContaining('Termux'), findsOneWidget);
    expect(find.text('অবস্থা দেখুন'), findsOneWidget);
  });
}
