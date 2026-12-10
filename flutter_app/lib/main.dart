import 'package:material_ui/material_ui.dart';

import 'local_api.dart';
import 'builder_launcher.dart';

void main() => runApp(const GreenBullApp());

class GreenBullApp extends StatelessWidget {
  const GreenBullApp({super.key, this.request = localRequest, this.openBuilder = openLocalBuilder, this.openDesk = openPrivateDesk, this.notices = const NoticeControls()});
  final Future<Map<String, dynamic>> Function(bool) request;
  final Future<void> Function() openBuilder;
  final Future<void> Function() openDesk;
  final NoticeControls notices;

  @override
  Widget build(BuildContext context) => MaterialApp(
    theme: ThemeData(colorSchemeSeed: const Color(0xFF10B981), useMaterial3: true),
    darkTheme: ThemeData(colorSchemeSeed: const Color(0xFF10B981), brightness: Brightness.dark, useMaterial3: true,
        scaffoldBackgroundColor: const Color(0xFF0B1210)),
    themeMode: ThemeMode.system,
    home: LaunchRiskGate(child: MarketStatus(request: request, openBuilder: openBuilder, openDesk: openDesk, notices: notices)),
  );
}

// Per fresh Flutter application instance. Acknowledgement is UI-only and
// deliberately does not call a broker, strategy, market or server endpoint.
const launchDisclaimerVersion = '2026-12-05.1';

class LaunchRiskGate extends StatefulWidget {
  const LaunchRiskGate({super.key, required this.child});
  final Widget child;

  @override
  State<LaunchRiskGate> createState() => _LaunchRiskGateState();
}

class _LaunchRiskGateState extends State<LaunchRiskGate> {
  bool acknowledged = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) showRiskDisclaimer();
    });
  }

  Future<void> showRiskDisclaimer() async {
    final accepted = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (dialogContext) => PopScope(
        canPop: false,
        child: AlertDialog(
          scrollable: true,
          title: const Text('Market Risk Disclaimer'),
          content: const Text(
            'Version $launchDisclaimerVersion\n\n'
            'Market trading involves risk, including loss of capital. '
            'Leveraged derivatives can produce substantial losses. '
            'Green Bull analysis and AI output are informational; data may be delayed, incomplete or wrong. '
            'Historical performance and backtests do not guarantee future results. '
            'Paper orders are simulated; live orders may execute with real money, '
            'slippage, fees, rejection or partial fills. No returns are guaranteed. '
            'Verify instruments, account, risk settings and orders independently. '
            'Accepting this notice does not start, stop or change any server-owned strategy.',
          ),
          actions: [
            FilledButton(
              key: const Key('acknowledgeRisk'),
              onPressed: () => Navigator.of(dialogContext).pop(true),
              child: const Text('I understand and acknowledge'),
            ),
          ],
        ),
      ),
    );
    if (!mounted) return;
    if (accepted == true) {
      setState(() => acknowledged = true);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (acknowledged) return widget.child;
    return Scaffold(
      appBar: AppBar(title: const Text('Green Bull')),
      body: Center(
        child: OutlinedButton(
          onPressed: showRiskDisclaimer,
          child: const Text('Read risk disclaimer'),
        ),
      ),
    );
  }
}

/// Injectable Android notification controls (real platform channel by default).
class NoticeControls {
  const NoticeControls({this.state = notificationState, this.enable = enableNotifications, this.disable = disableNotifications});
  final Future<Map<String, dynamic>> Function() state;
  final Future<Map<String, dynamic>> Function() enable;
  final Future<Map<String, dynamic>> Function() disable;
}

String noticeStatusText(Map<String, dynamic>? s) {
  if (s == null) return 'নোটিফিকেশন অবস্থা জানা যায়নি।';
  final permission = s['permission'];
  final scheduled = s['scheduled'] == true;
  if (permission == 'denied') return 'নোটিফিকেশন বন্ধ: Android অনুমতি দেওয়া হয়নি।';
  if (scheduled) return 'অ্যাপ বন্ধ থাকলেও নোটিশ আসবে (প্রায় ১৫ মিনিট পরপর, সাইন-ইন থাকলে)। লক স্ক্রিনে কোনো ট্রেডিং তথ্য দেখায় না।';
  return 'নোটিফিকেশন চালু করা হয়নি।';
}

class MarketStatus extends StatefulWidget {
  const MarketStatus({super.key, required this.request, required this.openBuilder, required this.openDesk, this.notices = const NoticeControls()});
  final Future<Map<String, dynamic>> Function(bool) request;
  final Future<void> Function() openBuilder;
  final Future<void> Function() openDesk;
  final NoticeControls notices;

  @override
  State<MarketStatus> createState() => _MarketStatusState();
}

class _MarketStatusState extends State<MarketStatus> {
  Map<String, dynamic> spot = {};
  String message = '';
  bool busy = false;
  bool updating = false;
  Map<String, dynamic>? noticeState;

  @override
  void initState() {
    super.initState();
    refresh(false);
    loadNotice(widget.notices.state);
  }

  Future<void> loadNotice(Future<Map<String, dynamic>> Function() action) async {
    try {
      final next = await action();
      if (mounted) setState(() => noticeState = next);
    } catch (_) {
      if (mounted) setState(() => noticeState = null);
    }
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
    body: Center(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 720), child: ListView(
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
        Text(noticeStatusText(noticeState), key: const Key('noticeStatus')),
        OutlinedButton(
          key: const Key('toggleNotices'),
          onPressed: () => loadNotice(noticeState?['scheduled'] == true ? widget.notices.disable : widget.notices.enable),
          child: Text(noticeState?['scheduled'] == true ? 'নোটিফিকেশন বন্ধ করুন' : 'নোটিফিকেশন চালু করুন'),
        ),
        OutlinedButton(
          onPressed: busy ? null : () => refresh(false),
          child: const Text('অবস্থা দেখুন'),
        ),
        FilledButton(
          onPressed: busy || updating ? null : () => refresh(true),
          child: const Text('ডেটা আপডেট'),
        ),
      ],
    ))),
  );
}
