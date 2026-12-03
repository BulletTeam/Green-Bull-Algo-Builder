import 'package:material_ui/material_ui.dart';

import 'local_api.dart';
import 'builder_launcher.dart';

void main() => runApp(const GreenBullApp());

class GreenBullApp extends StatelessWidget {
  const GreenBullApp({super.key, this.request = localRequest, this.openBuilder = openLocalBuilder, this.openDesk = openPrivateDesk});
  final Future<Map<String, dynamic>> Function(bool) request;
  final Future<void> Function() openBuilder;
  final Future<void> Function() openDesk;

  @override
  Widget build(BuildContext context) => MaterialApp(
    theme: ThemeData(colorSchemeSeed: Colors.green),
    home: MarketStatus(request: request, openBuilder: openBuilder, openDesk: openDesk),
  );
}

class MarketStatus extends StatefulWidget {
  const MarketStatus({super.key, required this.request, required this.openBuilder, required this.openDesk});
  final Future<Map<String, dynamic>> Function(bool) request;
  final Future<void> Function() openBuilder;
  final Future<void> Function() openDesk;

  @override
  State<MarketStatus> createState() => _MarketStatusState();
}

class _MarketStatusState extends State<MarketStatus> {
  Map<String, dynamic> spot = {};
  String message = '';
  bool busy = false;
  bool updating = false;

  @override
  void initState() {
    super.initState();
    refresh(false);
  }

  Future<void> refresh(bool start) async {
    if (busy) return;
    setState(() {
      busy = true;
      message = '';
    });
    try {
      if (start) await widget.request(true);
      final data = await widget.request(false);
      final rows = data['spot'] as Map<String, dynamic>;
      final running = (data['update'] as Map)['running'] as bool;
      if (mounted) {
        setState(() {
          spot = rows;
          updating = running;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          spot = {};
          updating = false;
          message = 'ডেটা পাওয়া যায়নি। Termux-এ market API চালিয়ে আবার চেষ্টা করুন।';
        });
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Green Bull')),
    body: ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Text('মার্কেট ডেটা', style: Theme.of(context).textTheme.headlineSmall),
        if (busy) const LinearProgressIndicator(),
        if (message.isNotEmpty) Text(message),
        if (updating) const Text('ডেটা আপডেট চলছে'),
        for (final entry in spot.entries)
          ListTile(
            title: Text(entry.key),
            subtitle: Text('${entry.value['bars']} বার'),
          ),
        OutlinedButton(
          onPressed: () async {
            try {
              await widget.openBuilder();
            } catch (_) {
              if (context.mounted) {
                ScaffoldMessenger.of(context).showSnackBar(
                  const SnackBar(content: Text('Builder খোলা যায়নি।')),
                );
              }
            }
          },
          child: const Text('Algo Builder খুলুন'),
        ),
        OutlinedButton(
          onPressed: () async {
            try {
              await widget.openDesk();
            } catch (_) {
              if (context.mounted) {
                ScaffoldMessenger.of(context).showSnackBar(
                  const SnackBar(content: Text('Private Desk খোলা যায়নি।')),
                );
              }
            }
          },
          child: const Text('Secure Private Desk'),
        ),
        const Text('HTTPS Login (8443) · অ্যাপের ভিতরে Trading workspace। বৈধ TLS certificate আবশ্যক। Local Builder এই লগইনে সুরক্ষিত নয়।'),
        OutlinedButton(
          onPressed: busy ? null : () => refresh(false),
          child: const Text('অবস্থা দেখুন'),
        ),
        FilledButton(
          onPressed: busy || updating ? null : () => refresh(true),
          child: const Text('ডেটা আপডেট'),
        ),
      ],
    ),
  );
}
