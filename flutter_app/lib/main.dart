import 'package:material_ui/material_ui.dart';

import 'local_api.dart';
import 'builder_launcher.dart';

void main() => runApp(const GreenBullApp(vpsDesk: bool.fromEnvironment('GB_VPS_DESK')));

class GreenBullApp extends StatelessWidget {
  const GreenBullApp({super.key, this.request = localRequest, this.openBuilder = openLocalBuilder, this.openDesk = openPrivateDesk, this.notices = const NoticeControls(), this.vpsDesk = false});
  final Future<Map<String, dynamic>> Function(bool) request;
  final Future<void> Function() openBuilder;
  final Future<void> Function() openDesk;
  final NoticeControls notices;
  final bool vpsDesk;

  @override
  Widget build(BuildContext context) => MaterialApp(
    debugShowCheckedModeBanner: false,
    theme: _greenBullTheme(Brightness.light),
    darkTheme: _greenBullTheme(Brightness.dark),
    themeMode: ThemeMode.dark,
    home: LaunchRiskGate(child: vpsDesk
        ? _VpsDeskHome(openDesk: openDesk, notices: notices)
        : MarketStatus(request: request, openBuilder: openBuilder, openDesk: openDesk, notices: notices)),
  );
}

class _VpsDeskHome extends StatefulWidget {
  const _VpsDeskHome({required this.openDesk, required this.notices});
  final Future<void> Function() openDesk;
  final NoticeControls notices;

  @override
  State<_VpsDeskHome> createState() => _VpsDeskHomeState();
}

class _VpsDeskHomeState extends State<_VpsDeskHome> {
  bool opening = false;
  bool failed = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) open();
    });
  }

  Future<void> open() async {
    if (opening) return;
    setState(() {
      opening = true;
      failed = false;
    });
    try {
      await widget.openDesk();
    } catch (_) {
      if (mounted) setState(() => failed = true);
    } finally {
      if (mounted) setState(() => opening = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Green Bull')),
    body: SafeArea(child: Center(child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 640),
      child: ListView(
        key: const Key('nativeVpsHomeScroll'),
        padding: const EdgeInsets.all(24),
        children: [
          if (failed) const Padding(
            padding: EdgeInsets.only(bottom: 12),
            child: Text('VPS ডেস্ক খোলা যায়নি।', textAlign: TextAlign.center),
          ),
          FilledButton.icon(
            key: const Key('openVpsDesk'),
            onPressed: opening ? null : open,
            icon: const Icon(Icons.lock_outline),
            label: Text(failed ? 'আবার চেষ্টা করুন' : 'Secure Private Desk'),
          ),
          const SizedBox(height: 12),
          _NoticeControlsPanel(controls: widget.notices),
        ],
      ),
    ))),
  );
}

const _night = Color(0xFF0B1210);
const _emerald = Color(0xFF10B981);

ThemeData _greenBullTheme(Brightness brightness) {
  final dark = brightness == Brightness.dark;
  final scheme = ColorScheme.fromSeed(seedColor: _emerald, brightness: brightness)
      .copyWith(
    surface: dark ? _night : const Color(0xFFF5F8F6),
    surfaceContainer: dark ? const Color(0xFF12201A) : Colors.white,
    onSurface: dark ? const Color(0xFFEAF3ED) : const Color(0xFF12251B),
    onSurfaceVariant: dark ? const Color(0xFFA9BDB1) : const Color(0xFF42594B),
    outlineVariant: dark ? const Color(0xFF30463B) : const Color(0xFFC9D8CE),
    primary: dark ? const Color(0xFF65DAB0) : const Color(0xFF006647),
    onPrimary: dark ? const Color(0xFF05241A) : Colors.white,
  );
  final base = ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    scaffoldBackgroundColor: scheme.surface,
    visualDensity: VisualDensity.standard,
  );
  final shape = RoundedRectangleBorder(borderRadius: BorderRadius.circular(12));
  return base.copyWith(
    textTheme: base.textTheme.copyWith(
      headlineSmall: base.textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w700, letterSpacing: -0.35),
      titleLarge: base.textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700),
      titleMedium: base.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700),
      bodyMedium: base.textTheme.bodyMedium?.copyWith(height: 1.4),
    ),
    filledButtonTheme: FilledButtonThemeData(style: FilledButton.styleFrom(
      minimumSize: const Size(48, 48), shape: shape, padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
    )),
    outlinedButtonTheme: OutlinedButtonThemeData(style: OutlinedButton.styleFrom(
      minimumSize: const Size(48, 48), shape: shape, padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
    )),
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

bool _knownNoticeState(Map<String, dynamic>? state) =>
    state != null &&
    const ['granted', 'denied', 'not_required'].contains(state['permission']) &&
    state['scheduled'] is bool && state['system_enabled'] is bool;

String noticeStatusText(Map<String, dynamic>? s) {
  if (!_knownNoticeState(s)) return 'নোটিফিকেশন অবস্থা জানা যায়নি।';
  final state = s!;
  if (state['permission'] == 'denied') return 'নোটিফিকেশন বন্ধ: Android অনুমতি দেওয়া হয়নি।';
  if (state['system_enabled'] == false) {
    return 'নোটিফিকেশন বন্ধ: Android Settings থেকে এই অ্যাপের নোটিফিকেশন চালু করুন।';
  }
  if (state['scheduled'] == true) {
    return 'পটভূমিতে নোটিশ চেক চালু (প্রায় ১৫ মিনিট পরপর, সাইন-ইন থাকলে)। Android Settings ও সংযোগের ওপর ডেলিভারি নির্ভর করে। লক স্ক্রিনে কোনো ট্রেডিং তথ্য দেখায় না।';
  }
  return 'নোটিফিকেশন চালু করা হয়নি।';
}

// Both entry points share the same device-only controls. Never request
// permission or enable delivery during app launch or status refresh.
class _NoticeControlsPanel extends StatefulWidget {
  const _NoticeControlsPanel({required this.controls});
  final NoticeControls controls;

  @override
  State<_NoticeControlsPanel> createState() => _NoticeControlsPanelState();
}

class _NoticeControlsPanelState extends State<_NoticeControlsPanel> with WidgetsBindingObserver {
  bool busy = false;
  Map<String, dynamic>? noticeState;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    load(widget.controls.state);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && mounted) {
      load(widget.controls.state);
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  Future<void> load(Future<Map<String, dynamic>> Function() action) async {
    if (busy) return;
    setState(() => busy = true);
    try {
      final next = await action();
      if (mounted) setState(() => noticeState = next);
    } catch (_) {
      if (mounted) setState(() => noticeState = null);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final known = _knownNoticeState(noticeState);
    final scheduled = known && noticeState!['scheduled'] == true;
    final systemBlocked = known && noticeState!['permission'] != 'denied'
        && noticeState!['system_enabled'] == false;
    final refreshOnly = !known || (systemBlocked && !scheduled);
    return _ShellPanel(children: [
      Text('ডিভাইস নোটিফিকেশন', style: theme.textTheme.titleMedium),
      const SizedBox(height: 5),
      Text(busy ? 'নোটিফিকেশনের অবস্থা যাচাই হচ্ছে।' : noticeStatusText(noticeState),
        key: const Key('noticeStatus'),
        style: theme.textTheme.bodyMedium?.copyWith(color: theme.colorScheme.onSurfaceVariant)),
      const SizedBox(height: 8),
      OutlinedButton(
        key: const Key('toggleNotices'),
        onPressed: busy ? null : () => load(refreshOnly
          ? widget.controls.state
          : scheduled ? widget.controls.disable : widget.controls.enable),
        child: Text(refreshOnly ? 'নোটিফিকেশনের অবস্থা যাচাই করুন'
          : scheduled ? 'নোটিফিকেশন বন্ধ করুন' : 'নোটিফিকেশন চালু করুন'),
      ),
    ]);
  }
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
  Map<String, Map<String, dynamic>> spot = {};
  bool observed = false;
  bool unavailable = false;
  bool busy = false;
  bool updating = false;
  @override
  void initState() {
    super.initState();
    refresh(false);
  }

  Future<void> refresh(bool start) async {
    if (busy) return;
    setState(() => busy = true);
    try {
      if (start) await widget.request(true);
      final data = await widget.request(false);
      final rawRows = data['spot'];
      final update = data['update'];
      if (rawRows is! Map || update is! Map || update['running'] is! bool) {
        throw const FormatException('Unrecognized local market status');
      }
      final rows = <String, Map<String, dynamic>>{};
      for (final row in rawRows.entries) {
        final values = row.value;
        if (row.key is! String || values is! Map ||
            values['bars'] is! int || (values['bars'] as int) < 0) {
          throw const FormatException('Unrecognized archive inventory row');
        }
        rows[row.key as String] = Map<String, dynamic>.from(values);
      }
      if (mounted) {
        setState(() {
          spot = rows;
          observed = true;
          unavailable = false;
          updating = update['running'] as bool;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          unavailable = true;
          updating = false;
        });
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _open(Future<void> Function() action, String error) async {
    try {
      await action();
    } catch (_) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error)));
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final hasBars = spot.values.any((row) => (row['bars'] as int) > 0);
    final String state;
    final String detail;
    final IconData symbol;
    if (busy) {
      state = 'আর্কাইভ যাচাই চলছে';
      detail = observed ? 'নতুন ফল না আসা পর্যন্ত নিচে আগের হিসাব দেখানো হচ্ছে।' : 'স্থানীয় Market API থেকে আর্কাইভের অবস্থা পড়া হচ্ছে।';
      symbol = Icons.sync;
    } else if (unavailable) {
      state = observed ? 'আগের হিসাব · যাচাই হয়নি' : 'আর্কাইভের অবস্থা জানা যায়নি';
      detail = 'স্থানীয় Market API-তে সাড়া নেই বা তথ্য পড়া যায়নি। Termux service দেখে আবার চেষ্টা করুন।';
      symbol = Icons.cloud_off_outlined;
    } else if (updating) {
      state = 'আর্কাইভ আপডেট চলছে';
      detail = 'শেষ যাচাইয়ের হিসাব নিচে আছে। কাজ শেষ হলে আবার অবস্থা দেখুন।';
      symbol = Icons.sync;
    } else if (hasBars) {
      state = 'সংরক্ষিত আর্কাইভ পাওয়া গেছে';
      detail = 'এগুলো সংরক্ষিত বারের সংখ্যা, বাজারের বর্তমান দাম নয়।';
      symbol = Icons.inventory_2_outlined;
    } else {
      state = 'সংরক্ষিত বার নেই';
      detail = 'স্থানীয় Market API সাড়া দিয়েছে, কিন্তু আর্কাইভে কোনো বার পাওয়া যায়নি।';
      symbol = Icons.inventory_2_outlined;
    }
    return Scaffold(
      body: SafeArea(child: Center(child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 640),
        child: ListView(
          key: const Key('nativeHomeScroll'),
          padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
          children: [
            Row(children: [
              ExcludeSemantics(child: Container(
                width: 38, height: 38,
                decoration: BoxDecoration(
                  color: const Color(0xFF12201A),
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: const Color(0xFF38584B)),
                ),
                alignment: Alignment.center,
                child: const CustomPaint(size: Size(38, 38), painter: _BullMark()),
              )),
              const SizedBox(width: 11),
              Expanded(child: Text('Green Bull', style: theme.textTheme.titleLarge)),
            ]),
            const SizedBox(height: 16),
            _ShellPanel(
              prominent: true,
              children: [
                Text('PRIVATE WORKSPACE', style: theme.textTheme.labelSmall?.copyWith(
                  color: const Color(0xFF83DAB6), fontWeight: FontWeight.w700, letterSpacing: 1.1,
                )),
                const SizedBox(height: 5),
                Text('আপনার ট্রেডিং ডেস্ক', style: theme.textTheme.headlineSmall?.copyWith(color: Colors.white)),
                const SizedBox(height: 5),
                Text('সেভ করা স্ট্র্যাটেজি, গবেষণা ও ট্রেডিং দেখতে আপনার অ্যাকাউন্টে সাইন ইন করুন।',
                  style: theme.textTheme.bodyMedium?.copyWith(color: const Color(0xFFC2D7CB))),
                const SizedBox(height: 12),
                FilledButton.icon(
                  key: const Key('openSecureDesk'),
                  style: FilledButton.styleFrom(backgroundColor: _emerald, foregroundColor: _night),
                  onPressed: () => _open(widget.openDesk, 'Private Desk খোলা যায়নি।'),
                  icon: const Icon(Icons.lock_outline),
                  label: const Text('Secure Private Desk'),
                ),
                const SizedBox(height: 7),
                Text('HTTPS · 8443', style: theme.textTheme.labelMedium?.copyWith(color: const Color(0xFFC2D7CB))),
              ],
            ),
            const SizedBox(height: 12),
            _ShellPanel(children: [
              Text('Algo Builder', style: theme.textTheme.titleMedium),
              const SizedBox(height: 3),
              Text('লোকাল এডিটর। Private Desk-এর সাইন-ইন এখানে প্রযোজ্য নয়।',
                style: theme.textTheme.bodyMedium?.copyWith(color: colors.onSurfaceVariant)),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                key: const Key('openLocalBuilder'),
                onPressed: () => _open(widget.openBuilder, 'Builder খোলা যায়নি।'),
                icon: const Icon(Icons.tune),
                label: const Text('Algo Builder খুলুন'),
              ),
            ]),
            const SizedBox(height: 12),
            _ShellPanel(children: [
              Text('মার্কেট আর্কাইভ', style: theme.textTheme.titleMedium),
              const SizedBox(height: 9),
              Semantics(
                liveRegion: true,
                child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Icon(symbol, size: 18, color: unavailable ? colors.error : colors.primary),
                  const SizedBox(width: 8),
                  Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(state, key: const Key('archiveStatus'), style: theme.textTheme.labelLarge),
                    const SizedBox(height: 3),
                    Text(detail, style: theme.textTheme.bodySmall?.copyWith(color: colors.onSurfaceVariant)),
                  ])),
                ]),
              ),
              if (busy) ...[
                const SizedBox(height: 8),
                const LinearProgressIndicator(semanticsLabel: 'আর্কাইভ যাচাই চলছে'),
              ],
              if (observed)
                for (final entry in spot.entries) ...[
                  Divider(color: colors.outlineVariant),
                  _ArchiveRow(instrument: entry.key, data: entry.value),
                ],
              const SizedBox(height: 9),
              Wrap(spacing: 8, runSpacing: 6, children: [
                OutlinedButton(
                  key: const Key('checkArchive'),
                  onPressed: busy ? null : () => refresh(false),
                  child: const Text('অবস্থা দেখুন'),
                ),
                OutlinedButton(
                  key: const Key('updateArchive'),
                  onPressed: busy || updating ? null : () => refresh(true),
                  child: const Text('ডেটা আপডেট'),
                ),
              ]),
            ]),
            const SizedBox(height: 12),
            _NoticeControlsPanel(controls: widget.notices),
          ],
        ),
      ))),
    );
  }
}

class _ArchiveRow extends StatelessWidget {
  const _ArchiveRow({required this.instrument, required this.data});
  final String instrument;
  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final asOf = data['last_day'];
    final date = asOf is String && RegExp(r'^\d{4}-\d{2}-\d{2}$').hasMatch(asOf) ? asOf : null;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Wrap(
        alignment: WrapAlignment.spaceBetween, spacing: 12, runSpacing: 3,
        children: [
          Text(instrument, style: theme.textTheme.labelLarge),
          Text('${data['bars']} বার', style: theme.textTheme.bodyMedium?.copyWith(
            fontFeatures: const [FontFeature.tabularFigures()],
          )),
          if (date != null) Text('শেষ সংরক্ষিত দিন: $date',
            style: theme.textTheme.bodySmall?.copyWith(
              color: theme.colorScheme.onSurfaceVariant,
              fontFeatures: const [FontFeature.tabularFigures()],
            )),
        ],
      ),
    );
  }
}

class _ShellPanel extends StatelessWidget {
  const _ShellPanel({this.prominent = false, required this.children});
  final bool prominent;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return DecoratedBox(
      decoration: BoxDecoration(
        color: prominent ? const Color(0xFF12201A) : colors.surfaceContainer,
        border: Border.all(color: prominent ? const Color(0xFF38584B) : colors.outlineVariant),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children),
      ),
    );
  }
}


// Geometry matches the launcher identity; a local vector adds no assets or I/O.
class _BullMark extends CustomPainter {
  const _BullMark();

  @override
  void paint(Canvas canvas, Size size) {
    canvas.save();
    canvas.scale(size.width / 108, size.height / 108);
    final silhouette = Path()
      ..moveTo(24, 35)..cubicTo(29, 42, 38, 43, 44, 38)
      ..lineTo(50, 42)..lineTo(58, 42)..lineTo(64, 38)
      ..cubicTo(70, 43, 79, 42, 84, 35)..cubicTo(83, 48, 76, 53, 67, 54)
      ..lineTo(65, 67)..lineTo(57, 76)..lineTo(51, 76)..lineTo(43, 67)..lineTo(41, 54)
      ..cubicTo(32, 53, 25, 48, 24, 35)..close();
    canvas.drawPath(silhouette, Paint()..color = const Color(0xFF37D6A0));
    final detail = Paint()
      ..color = const Color(0xFF0D1C16)..strokeWidth = 2.6..strokeCap = StrokeCap.round;
    canvas.drawLine(const Offset(43, 54), const Offset(49, 58), detail);
    canvas.drawLine(const Offset(65, 54), const Offset(59, 58), detail);
    canvas.drawLine(const Offset(51, 66), const Offset(57, 66), detail);
    canvas.restore();
  }

  @override
  bool shouldRepaint(_BullMark oldDelegate) => false;
}
