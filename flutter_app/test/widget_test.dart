import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:green_bull/main.dart';

void main() {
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
    await tester.pumpAndSettle();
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
    await tester.pumpAndSettle();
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
    await tester.pumpAndSettle();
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
    await tester.pumpAndSettle();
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
    await tester.pumpAndSettle();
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
      GreenBullApp(request: (_) async => throw StateError('offline')),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('Termux'), findsOneWidget);
    expect(find.text('অবস্থা দেখুন'), findsOneWidget);
  });
}
