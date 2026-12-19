import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

import 'core/connection.dart';
import 'features/workspace.dart';
import 'app/theme.dart';

void main() => runApp(const Athena());

const pages = [
  'Command Center',
  'Session Investigator',
  'Campaigns',
  'Model Lab',
  'Red-Team Console',
  'Replay',
  'Sources',
  'Settings',
];
const icons = [
  Icons.dashboard_outlined,
  Icons.manage_search,
  Icons.hub_outlined,
  Icons.science_outlined,
  Icons.terminal,
  Icons.history,
  Icons.language,
  Icons.tune,
];
const slugs = [
  '',
  'sessions',
  'campaigns',
  'models',
  'fixtures',
  'replay',
  'sources',
  'settings',
];

class Athena extends StatefulWidget {
  const Athena({super.key, this.route, this.connection});
  final AthenaConnection? connection;
  final String? route;
  @override
  State<Athena> createState() => _AthenaState();
}

class _AthenaState extends State<Athena> {
  late final data = widget.connection ?? AthenaConnection();
  int page = 0, density = 1;
  bool projector = false;
  final key = GlobalKey<NavigatorState>();
  @override
  void initState() {
    super.initState();
    final parts = Uri.parse(
      widget.route ??
          WidgetsBinding.instance.platformDispatcher.defaultRouteName,
    ).pathSegments;
    if (parts.isNotEmpty) {
      page = slugs.indexOf(parts.first).clamp(0, 7);
      if (parts.length > 1) {
        if (page == 1) {
          data.selected = parts[1];
        } else if (page == 2) {
          data.group = parts[1];
        }
      }
    }
    if (data.tape.isEmpty) data.init();
  }

  @override
  void dispose() {
    data.dispose();
    super.dispose();
  }

  void go(int index) {
    setState(() => page = index);
    final id = index == 1
        ? data.selected
        : index == 2
        ? data.group
        : null;
    SystemNavigator.routeInformationUpdated(
      uri: Uri.parse('/${slugs[index]}${id == null ? '' : '/$id'}'),
    );
  }

  Future<void> palette() async {
    final value = await showDialog<int>(
      context: key.currentContext!,
      builder: (context) {
        var query = '';
        return StatefulBuilder(
          builder: (context, update) => AlertDialog(
            title: TextField(
              autofocus: true,
              decoration: const InputDecoration(hintText: 'Jump to a view'),
              onChanged: (v) => update(() => query = v.toLowerCase()),
              onSubmitted: (_) {
                final i = pages.indexWhere(
                  (p) => p.toLowerCase().contains(query),
                );
                if (i >= 0) Navigator.pop(context, i);
              },
            ),
            content: SizedBox(
              width: 360,
              child: SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    for (int i = 0; i < pages.length; i++)
                      if (pages[i].toLowerCase().contains(query))
                        ListTile(
                          leading: Icon(icons[i]),
                          title: Text(pages[i]),
                          trailing: Text('Alt ${i + 1}', style: mono),
                          onTap: () => Navigator.pop(context, i),
                        ),
                  ],
                ),
              ),
            ),
          ),
        );
      },
    );
    if (value != null && mounted) go(value);
  }

  @override
  Widget build(BuildContext context) => MaterialApp(
    theme: theme(projector, density),
    navigatorKey: key,
    title: 'Athena',
    debugShowCheckedModeBanner: false,
    initialRoute: '/',
    home: CallbackShortcuts(
      bindings: {
        const SingleActivator(LogicalKeyboardKey.keyK, control: true): palette,
        for (final (i, k) in [
          LogicalKeyboardKey.digit1,
          LogicalKeyboardKey.digit2,
          LogicalKeyboardKey.digit3,
          LogicalKeyboardKey.digit4,
          LogicalKeyboardKey.digit5,
          LogicalKeyboardKey.digit6,
          LogicalKeyboardKey.digit7,
          LogicalKeyboardKey.digit8,
        ].indexed)
          SingleActivator(k, alt: true): () => go(i),
      },
      child: Focus(
        autofocus: true,
        child: ListenableBuilder(
          listenable: data,
          builder: (context, _) {
            final width = MediaQuery.sizeOf(context).width;
            final narrow = width < 780;
            final rail =
                width >= 1240 &&
                MediaQuery.textScalerOf(context).scale(14) < 18;
            final show = rail || narrow;
            final nav = Material(
              color: surface,
              child: SafeArea(
                child: Column(
                  children: [
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 26),
                      child: Row(
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          const Icon(
                            Icons.shield_outlined,
                            color: brass,
                            size: 30,
                          ),
                          if (show)
                            const Text(
                              '  ATHENA',
                              style: TextStyle(
                                letterSpacing: 4,
                                fontWeight: FontWeight.bold,
                                fontSize: 19,
                              ),
                            ),
                        ],
                      ),
                    ),
                    Expanded(
                      child: ListView(
                        padding: const EdgeInsets.all(10),
                        children: [
                          for (int i = 0; i < pages.length; i++)
                            Padding(
                              padding: const EdgeInsets.only(bottom: 4),
                              child: Tooltip(
                                message: '${pages[i]}  •  Alt ${i + 1}',
                                child: Material(
                                  color: page == i
                                      ? const Color(0xff302d27)
                                      : surface,
                                  borderRadius: BorderRadius.circular(7),
                                  child: InkWell(
                                    onTap: () {
                                      if (narrow) {
                                        key.currentState!.pop();
                                      }
                                      go(i);
                                    },
                                    child: Padding(
                                      padding: const EdgeInsets.symmetric(
                                        horizontal: 12,
                                        vertical: 15,
                                      ),
                                      child: Row(
                                        mainAxisAlignment: show
                                            ? MainAxisAlignment.start
                                            : MainAxisAlignment.center,
                                        children: [
                                          Icon(
                                            icons[i],
                                            size: 20,
                                            color: page == i ? brass : muted,
                                          ),
                                          if (show) ...[
                                            const SizedBox(width: 12),
                                            Expanded(
                                              child: Text(
                                                pages[i],
                                                style: TextStyle(
                                                  fontSize: 14,
                                                  color: page == i
                                                      ? brass
                                                      : muted,
                                                  fontWeight: FontWeight.bold,
                                                ),
                                              ),
                                            ),
                                          ],
                                        ],
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                            ),
                        ],
                      ),
                    ),
                    if (show)
                      const Padding(
                        padding: EdgeInsets.all(20),
                        child: Text('ANALYST CONSOLE', style: caption),
                      ),
                  ],
                ),
              ),
            );
            final body = Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Padding(
                  padding: EdgeInsets.fromLTRB(narrow ? 4 : 24, 16, 16, 12),
                  child: Row(
                    children: [
                      if (narrow)
                        Builder(
                          builder: (context) => IconButton(
                            tooltip: 'Navigation',
                            onPressed: () => Scaffold.of(context).openDrawer(),
                            icon: const Icon(Icons.menu),
                          ),
                        ),
                      Expanded(
                        child: Text(
                          pages[page],
                          style: TextStyle(
                            fontSize: narrow ? 19 : 25,
                            fontWeight: FontWeight.bold,
                          ),
                        ),
                      ),
                      if (!narrow)
                        TextButton.icon(
                          onPressed: palette,
                          icon: const Icon(Icons.search, size: 16),
                          label: const Text('Jump to   Ctrl K'),
                        ),
                      if (!narrow) const SizedBox(width: 18),
                      tag(data.source, data.source == 'LIVE' ? green : brass),
                    ],
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 24),
                  child: Wrap(
                    spacing: 14,
                    children: [
                      Text(
                        data.status,
                        style: mono.copyWith(
                          color: data.link is Online ? green : muted,
                        ),
                      ),
                      if (data.message.isNotEmpty)
                        Text(
                          data.message,
                          style: const TextStyle(color: brass),
                        ),
                    ],
                  ),
                ),
                const SizedBox(height: 14),
                const Divider(height: 1, color: line),
                Expanded(
                  child: Workspace(
                    key: ValueKey(page),
                    data: data,
                    page: page,
                    go: go,
                    projector: projector,
                    density: density,
                    appearance: (p, d) => setState(() {
                      projector = p;
                      density = d;
                    }),
                  ),
                ),
              ],
            );
            return Scaffold(
              drawer: narrow ? Drawer(child: nav) : null,
              body: SafeArea(
                child: Row(
                  children: [
                    if (!narrow) SizedBox(width: rail ? 220 : 72, child: nav),
                    Expanded(child: body),
                  ],
                ),
              ),
            );
          },
        ),
      ),
    ),
  );
}
