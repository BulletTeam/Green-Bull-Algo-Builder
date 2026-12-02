import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:green_bull/main.dart';

void main() {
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
