import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:hive_flutter/hive_flutter.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api_client.dart';
import 'l10n.dart';

final apiProvider = Provider((ref) => GridSentinelApi());
final langProvider = StateProvider<String>((ref) => "en");

void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await Hive.initFlutter();
  runApp(const ProviderScope(child: GridSentinelApp()));
}

class GridSentinelApp extends StatelessWidget {
  const GridSentinelApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: "GridSentinel",
      theme: ThemeData(
        colorSchemeSeed: const Color(0xFF047857),
        useMaterial3: true,
      ),
      home: const LoginScreen(),
    );
  }
}

class LoginScreen extends ConsumerWidget {
  const LoginScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final lang = ref.watch(langProvider);
    return Scaffold(
      appBar: AppBar(
        title: Text(tr(lang, "app_title")),
        actions: [
          DropdownButton<String>(
            value: lang,
            underline: const SizedBox(),
            items: const [
              DropdownMenuItem(value: "en", child: Text("EN")),
              DropdownMenuItem(value: "ta", child: Text("தமிழ்")),
              DropdownMenuItem(value: "hi", child: Text("हिन्दी")),
            ],
            onChanged: (v) {
              if (v != null) ref.read(langProvider.notifier).state = v;
            },
          ),
        ],
      ),
      body: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Icon(Icons.electric_bolt, size: 64, color: Color(0xFF047857)),
            const SizedBox(height: 16),
            const Text(
              "GridSentinel Field & Consumer",
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 22, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 32),
            FilledButton.icon(
              style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(56)),
              icon: const Icon(Icons.engineering),
              label: Text(tr(lang, "login_lineman"), style: const TextStyle(fontSize: 16)),
              onPressed: () {
                Navigator.push(context, MaterialPageRoute(builder: (_) => const LinemanHomeScreen()));
              },
            ),
            const SizedBox(height: 16),
            OutlinedButton.icon(
              style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(56)),
              icon: const Icon(Icons.home),
              label: Text(tr(lang, "login_consumer"), style: const TextStyle(fontSize: 16)),
              onPressed: () {
                Navigator.push(context, MaterialPageRoute(builder: (_) => const ConsumerHomeScreen()));
              },
            ),
          ],
        ),
      ),
    );
  }
}

class LinemanHomeScreen extends ConsumerStatefulWidget {
  const LinemanHomeScreen({super.key});
  @override
  ConsumerState<LinemanHomeScreen> createState() => _LinemanHomeScreenState();
}

class _LinemanHomeScreenState extends ConsumerState<LinemanHomeScreen> {
  final List<Map<String, dynamic>> _checked = [];
  bool _completed = false;

  final List<Map<String, String>> _moves = const [
    {"id": "KSN1001", "pole": "P-12", "from": "R", "to": "B"},
    {"id": "KSN1004", "pole": "P-12", "from": "R", "to": "B"},
    {"id": "KSN1007", "pole": "P-12", "from": "R", "to": "B"},
    {"id": "KSN1006", "pole": "P-14", "from": "R", "to": "B"},
    {"id": "KSN1008", "pole": "P-14", "from": "R", "to": "B"},
    {"id": "KSN1028", "pole": "P-14", "from": "R", "to": "B"},
  ];

  @override
  Widget build(BuildContext context) {
    final lang = ref.watch(langProvider);
    return Scaffold(
      appBar: AppBar(title: Text("${tr(lang, 'work_orders')} · #WO-2291")),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            child: ListTile(
              title: const Text("DT-0457 · Feeder 11 (100 kVA)", style: TextStyle(fontWeight: FontWeight.bold)),
              subtitle: const Text("Issue: Phase Imbalance 38%\nAction: Move 6 connections R → B"),
              trailing: Chip(
                label: Text(_completed ? "COMPLETED" : "HIGH PRIORITY"),
                backgroundColor: _completed ? Colors.green.shade100 : Colors.red.shade100,
              ),
            ),
          ),
          const SizedBox(height: 12),
          ..._moves.map((m) {
            final isDone = _checked.any((e) => e["id"] == m["id"]);
            return CheckboxListTile(
              value: isDone,
              title: Text("${m['id']} · Pole ${m['pole']}"),
              subtitle: Text("Move ${m['from']} → ${m['to']}"),
              onChanged: (v) {
                setState(() {
                  if (v == true) {
                    _checked.add(m);
                  } else {
                    _checked.removeWhere((e) => e["id"] == m["id"]);
                  }
                });
              },
            );
          }),
          const SizedBox(height: 16),
          Row(
            children: [
              Expanded(
                child: OutlinedButton.icon(
                  style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(52)),
                  icon: const Icon(Icons.navigation),
                  label: Text(tr(lang, "navigate")),
                  onPressed: () async {
                    final uri = Uri.parse("https://www.google.com/maps/search/?api=1&query=13.0850,80.2101");
                    await launchUrl(uri, mode: LaunchMode.externalApplication);
                  },
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: FilledButton.icon(
                  style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(52)),
                  icon: const Icon(Icons.camera_alt),
                  label: Text(tr(lang, "mark_complete")),
                  onPressed: () async {
                    await ref.read(apiProvider).completeWorkOrderOrQueue("WO-2291", 13.0850, 80.2101);
                    setState(() => _completed = true);
                    if (context.mounted) {
                      ScaffoldMessenger.of(context).showSnackBar(
                        SnackBar(content: Text(tr(lang, "offline_queued"))),
                      );
                    }
                  },
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class ConsumerHomeScreen extends ConsumerStatefulWidget {
  const ConsumerHomeScreen({super.key});
  @override
  ConsumerState<ConsumerHomeScreen> createState() => _ConsumerHomeScreenState();
}

class _ConsumerHomeScreenState extends ConsumerState<ConsumerHomeScreen> {
  double _credits = 30.0;
  bool _acked = false;

  @override
  Widget build(BuildContext context) {
    final lang = ref.watch(langProvider);
    return Scaffold(
      appBar: AppBar(title: const Text("GridSentinel · KSN1019")),
      body: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Card(
              color: Colors.amber.shade50,
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      tr(lang, "alert_title"),
                      style: const TextStyle(fontSize: 17, fontWeight: FontWeight.bold),
                    ),
                    const SizedBox(height: 12),
                    const Text("• Run washing machine before 5 PM (solar hours)"),
                    const Text("• Set AC to 26 °C after 7 PM"),
                    const Text("• Charge EV / e-scooter after 11 PM"),
                    const SizedBox(height: 12),
                    const Chip(label: Text("Earn ₹15 bill credit")),
                    const SizedBox(height: 12),
                    Row(
                      children: [
                        Expanded(
                          child: OutlinedButton(
                            style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(48)),
                            onPressed: () {},
                            child: Text(tr(lang, "remind_me")),
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: FilledButton(
                            style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
                            onPressed: _acked
                                ? null
                                : () {
                                    setState(() {
                                      _acked = true;
                                      _credits += 15.0;
                                    });
                                  },
                            child: Text(_acked ? "✓ ${tr(lang, 'got_it')}" : tr(lang, "got_it")),
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 20),
            Card(
              child: ListTile(
                leading: const Icon(Icons.account_balance_wallet, color: Color(0xFF047857)),
                title: Text(tr(lang, "credits_label")),
                trailing: Text("₹${_credits.toStringAsFixed(0)}", style: const TextStyle(fontSize: 20, fontWeight: FontWeight.bold)),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
