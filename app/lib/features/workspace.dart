import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

import '../app/theme.dart';
import '../core/connection.dart';
import '../core/wire.dart';

class Workspace extends StatefulWidget {
  const Workspace({
    super.key,
    required this.data,
    required this.page,
    required this.go,
    required this.projector,
    required this.density,
    required this.appearance,
  });
  final AthenaConnection data;
  final int page, density;
  final bool projector;
  final void Function(int) go;
  final void Function(bool, int) appearance;
  @override
  State<Workspace> createState() => _WorkspaceState();
}

class _WorkspaceState extends State<Workspace> {
  AthenaConnection get d => widget.data;
  late final endpoint = TextEditingController(text: d.endpoint);
  final key = TextEditingController(), admin = TextEditingController();
  String filter = '';
  List<WireEvent>? frozen;
  double? target;
  int? commandIndex;
  Timer? playback;
  @override
  void dispose() {
    endpoint.dispose();
    key.dispose();
    admin.dispose();
    playback?.cancel();
    super.dispose();
  }

  void select(String id, {bool open = false}) {
    playback?.cancel();
    commandIndex = null;
    d.selected = id;
    d.details(id);
    d.changed();
    if (open) widget.go(1);
  }

  List<WireEvent> get ordered =>
      d.events.values.toList()..sort((a, b) => a.ts.compareTo(b.ts));
  Widget stats() {
    final ranked = d.ranked;
    final count = ranked.where((s) => s.priority >= .5).length;
    final b = d.budget;
    final metrics = [
      ('SESSIONS', '${ranked.length}', ivory),
      ('REVIEW', '$count', red),
      ('EVENTS', '${d.events.length}', ivory),
      ('ALERT BUDGET', b == null ? '—' : '${b.used} / ${b.target}', brass),
    ];
    return LayoutBuilder(
      builder: (context, c) {
        final n = c.maxWidth > 690 ? 4 : 2;
        return Wrap(
          spacing: 12,
          runSpacing: 12,
          children: [
            for (final (label, value, color) in metrics)
              Container(
                width: (c.maxWidth - 12 * (n - 1)) / n,
                decoration: BoxDecoration(
                  color: surface,
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(color: line),
                ),
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(label, style: caption),
                    const SizedBox(height: 8),
                    Text(
                      value,
                      style: mono.copyWith(fontSize: 24, color: color),
                    ),
                    if (label == 'ALERT BUDGET' && b != null) ...[
                      const SizedBox(height: 6),
                      bar(b.target == 0 ? 0 : b.used / b.target, brass),
                    ] else
                      const SizedBox(height: 11),
                  ],
                ),
              ),
          ],
        );
      },
    );
  }

  Widget queue() {
    final rows = d.ranked;
    return box('Triage queue', [
      if (rows.isEmpty)
        empty('No sessions in this window.')
      else
        SizedBox(
          height: (rows.length * 56.0).clamp(56, 336),
          child: ListView.builder(
            itemCount: rows.length,
            itemBuilder: (context, i) {
              final s = rows[i];
              return Material(
                color: (d.selected ?? rows.first.id) == s.id ? pane : surface,
                child: InkWell(
                  onTap: () => select(
                    s.id,
                    open:
                        widget.page == 1 ||
                        MediaQuery.sizeOf(context).width < 920,
                  ),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 9,
                    ),
                    child: Row(
                      children: [
                        Text((i + 1).toString().padLeft(2, '0'), style: mono),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                short(s.id),
                                style: mono.copyWith(
                                  color: ivory,
                                  fontSize: 14,
                                ),
                              ),
                              Text(
                                desc(s),
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                  color: muted,
                                  fontSize: 12,
                                ),
                              ),
                            ],
                          ),
                        ),
                        if (MediaQuery.sizeOf(context).width > 460)
                          SizedBox(
                            width: 78,
                            child: bar(s.priority, tone(s.priority)),
                          ),
                        const SizedBox(width: 10),
                        Text(
                          s.priority.toStringAsFixed(2),
                          style: mono.copyWith(color: tone(s.priority)),
                        ),
                        const Icon(Icons.chevron_right, size: 16, color: muted),
                      ],
                    ),
                  ),
                ),
              );
            },
          ),
        ),
    ], action: tag('RANKED', muted));
  }

  Widget inspector({bool full = false}) {
    final s = d.focus;
    if (s == null) {
      return box('Session detail', [empty('Select a session to inspect it.')]);
    }
    final f = s.features;
    final commands = ordered
        .where((e) => e.sessionId == s.id && e.command != null)
        .toList();
    final related = d.ranked.where(
      (o) =>
          o.campaignId == s.campaignId && o.id != s.id && s.campaignId != null,
    );
    return box(full ? 'Session investigator' : 'Selected session', [
      SelectableText(s.id, style: mono.copyWith(color: ivory, fontSize: 16)),
      const SizedBox(height: 10),
      Wrap(
        spacing: 6,
        runSpacing: 6,
        children: [tag(desc(s), tone(s.priority)), tag(s.state, muted)],
      ),
      const SizedBox(height: 10),
      pair('Priority', s.priority.toStringAsFixed(3), color: tone(s.priority)),
      bar(s.priority, tone(s.priority)),
      const SizedBox(height: 12),
      pair('First seen • UTC', clock(s.firstSeen)),
      pair('Source • ${s.ipDisplay}', short(s.ip)),
      pair('Failed logins', '${f.failedLoginCount}'),
      pair('Usernames', '${f.uniqueUsernames}'),
      pair('Commands', '${f.commandCount}'),
      pair('Attempts / min', f.loginAttemptsPerMin.toStringAsFixed(1)),
      if (!full)
        OutlinedButton(
          onPressed: () => select(s.id, open: true),
          child: const Text('Investigate session'),
        ),
      if (full) ...[
        pair('Duration', '${f.sessionDuration.toStringAsFixed(1)} s'),
        if (s.pValue != null) ...[
          pair('Empirical tail rank', s.pValue!.toStringAsFixed(3)),
          pair(
            'Campaign novelty',
            s.campaignNovelty?.toStringAsFixed(3) ?? '—',
          ),
          pair(
            'First admission',
            s.flagLatencyEvents == null
                ? 'Not admitted'
                : 'Event ${s.flagLatencyEvents} / ${s.flagLatencySeconds?.toStringAsFixed(2)} s',
          ),
          pair('Priority changes ≥ 0.25', '${s.prioritySwings}'),
          if (s.prefixFeatures != null)
            ExpansionTile(
              title: const Text('Prefix features'),
              children: [
                for (final e in s.prefixFeatures!.entries)
                  pair(
                    e.key.replaceAll('_', ' '),
                    (e.value as num).toStringAsFixed(3),
                  ),
              ],
            ),
        ],
        for (final r in s.reasons) ...[
          pair(r.feature, r.direction),
          if (r.weight != null) bar(r.weight!, brass),
        ],
        if (s.campaignId != null)
          TextButton(
            onPressed: () {
              d.group = s.campaignId;
              widget.go(2);
            },
            child: Text('Campaign • ${s.campaignId}'),
          ),
        for (final item in related)
          TextButton(
            onPressed: () => select(item.id),
            child: Text('Related • ${short(item.id)}'),
          ),
        const Divider(),
        const Text('COMMAND PLAYBACK', style: caption),
        if (commands.isEmpty)
          empty('No retained commands.')
        else ...[
          for (final e in commands.take(commandIndex ?? commands.length))
            pair(clock(e.ts), '\$ ${e.command}', color: green),
          OutlinedButton.icon(
            onPressed: () {
              playback?.cancel();
              final started = DateTime.parse(s.firstSeen);
              setState(() => commandIndex = 0);
              final watch = Stopwatch()..start();
              playback = Timer.periodic(const Duration(milliseconds: 80), (
                timer,
              ) {
                final n = commands
                    .where(
                      (e) =>
                          DateTime.parse(e.ts).difference(started) <=
                          watch.elapsed,
                    )
                    .length;
                if (n != commandIndex) setState(() => commandIndex = n);
                if (n == commands.length) timer.cancel();
              });
            },
            icon: const Icon(Icons.play_arrow),
            label: const Text('Play original timing'),
          ),
        ],
      ],
    ]);
  }

  Widget feed({bool single = false}) {
    final rows = (frozen ?? ordered).reversed
        .where(
          (e) =>
              (!single || e.sessionId == d.focus?.id) &&
              '${e.kind} ${e.sessionId} ${e.command ?? ''}'
                  .toLowerCase()
                  .contains(filter),
        )
        .toList();
    return box(
      single ? 'Event timeline' : 'Telemetry',
      [
        TextField(
          decoration: const InputDecoration(
            hintText: 'Filter events or sessions',
            prefixIcon: Icon(Icons.search),
          ),
          onChanged: (text) => setState(() => filter = text.toLowerCase()),
        ),
        const SizedBox(height: 8),
        if (rows.isEmpty)
          empty('No matching events.')
        else
          SizedBox(
            height: 225,
            child: ListView.builder(
              itemCount: rows.length,
              itemBuilder: (context, i) {
                final e = rows[i];
                return InkWell(
                  onTap: () => select(e.sessionId, open: true),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(vertical: 9),
                    child: Row(
                      children: [
                        Text(clock(e.ts), style: mono),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Text(
                            e.kind.replaceFirst('cowrie.', ''),
                            overflow: TextOverflow.ellipsis,
                            style: mono.copyWith(
                              color: e.kind.contains('failed') ? red : green,
                            ),
                          ),
                        ),
                        Text(short(e.sessionId), style: mono),
                      ],
                    ),
                  ),
                );
              },
            ),
          ),
      ],
      action: IconButton(
        tooltip: frozen == null ? 'Pause feed' : 'Resume feed',
        icon: Icon(frozen == null ? Icons.pause : Icons.play_arrow),
        onPressed: () =>
            setState(() => frozen = frozen == null ? ordered : null),
      ),
    );
  }

  Widget trend() => box('Priority history', [
    if (d.history.isEmpty)
      empty('Awaiting scores.')
    else
      Semantics(
        label: '${d.history.length} observations, latest ${d.history.last}',
        child: RepaintBoundary(
          child: CustomPaint(
            size: const Size(double.infinity, 100),
            painter: Trace(d.history),
          ),
        ),
      ),
    const SizedBox(height: 10),
    Text(
      d.local ? 'Fixture priority • event order' : 'Retained session updates',
      style: mono,
    ),
  ]);
  Widget stack(List<Widget> items) => Column(
    children: [
      for (final w in items) ...[w, const SizedBox(height: 16)],
    ],
  );
  Widget campaigns() {
    final current = d.campaigns[d.group] ?? d.campaigns.values.firstOrNull;
    return split(
      box('Campaigns', [
        if (current == null) empty('No campaign assignments available.'),
        for (final c in d.campaigns.values)
          ListTile(
            selected: current == c,
            title: Text(c.id),
            subtitle: Text('${c.members.length} sessions'),
            onTap: () => setState(() => d.group = c.id),
          ),
      ]),
      box('Membership', [
        if (current != null) ...[
          Text(current.fingerprint, style: mono),
          pair('First seen', clock(current.firstSeen)),
          pair('Last seen', clock(current.lastSeen)),
          pair(
            'Distinct sources',
            '${current.members.map((id) => d.sessions[id]?.ip).whereType<String>().toSet().length}',
          ),
          RepaintBoundary(
            child: CustomPaint(
              size: const Size(double.infinity, 240),
              painter: Network(current.members.take(6).toList()),
            ),
          ),
          for (final id in current.members)
            TextButton(
              onPressed: () => select(id, open: true),
              child: Text(id),
            ),
        ] else
          empty('Choose a campaign.'),
      ]),
    );
  }

  Widget secret(String label, TextEditingController c) => TextField(
    controller: c,
    obscureText: true,
    enableSuggestions: false,
    autocorrect: false,
    decoration: InputDecoration(labelText: label),
  );
  Widget lab() {
    final value = target ?? (d.budget?.target ?? 20).toDouble().clamp(0, 100);
    final research = d.focus?.scores.detectors != null;
    return split(
      box('Detector comparison', [
        Text(
          research
              ? 'Raw score / empirical tail rank'
              : 'Legacy composite  /  rule result',
          style: mono,
        ),
        if (research)
          const Text(
            'Compare tail ranks across models. Raw scales differ.',
            style: mono,
          ),
        if (d.sessions.isEmpty) empty('No session scores available.'),
        for (final s in d.ranked)
          if (s.scores.detectors != null)
            ExpansionTile(
              key: ValueKey(s.id),
              initiallyExpanded: d.focus?.id == s.id,
              title: Text(short(s.id)),
              subtitle: Text(
                s.scores.detectors!.containsKey('D6')
                    ? 'Rank ensemble'
                    : 'Collecting training prefixes',
              ),
              children: [
                for (final e in s.scores.detectors!.entries)
                  pair(
                    e.key,
                    '${(e.value as num).toStringAsPrecision(4)} / ${(s.scores.tailRanks?[e.key] as num?)?.toStringAsFixed(3) ?? '—'}',
                  ),
              ],
            )
          else
            pair(
              short(s.id),
              '${s.scores.legacyComposite?.toStringAsFixed(3) ?? '—'}  /  ${s.scores.ruleTriggered == true ? 'triggered' : 'clear'}',
            ),
      ]),
      stack([
        box('Daily alert limit', [
          pair('Target', '${value.round()} alerts'),
          Slider(
            min: 0,
            max: 100,
            divisions: 100,
            value: value,
            onChanged: (v) => setState(() => target = v),
          ),
          if (!d.local) ...[
            secret('Admin token', admin),
            TextButton(
              onPressed: () {
                d.action(
                  'budget',
                  admin.text,
                  method: 'PUT',
                  body: {'target': value.round()},
                );
                admin.clear();
              },
              child: const Text('Apply budget'),
            ),
          ] else
            empty('Preview only. Connect to edit the server limit.'),
        ]),
        box('Evaluation', [
          Text(d.evaluation?.status ?? 'NOT YET MEASURED', style: mono),
          if (d.evaluation != null)
            for (final e in d.evaluation!.metrics.entries)
              pair(e.key, e.value.toString()),
        ]),
      ]),
    );
  }

  Widget fixtures() => box('Labelled fixtures', [
    const Text('Local test records only. No packets are sent to a target.'),
    const SizedBox(height: 16),
    if (d.local)
      empty(
        'Connect to an offline Athena instance in Settings to insert labelled records.',
      )
    else
      secret('Inject token', admin),
    for (final name in ['benign', 'brute-force', 'spray'])
      ListTile(
        title: Text(name),
        trailing: OutlinedButton(
          onPressed: d.local
              ? null
              : () {
                  d.action('inject/$name', admin.text);
                  admin.clear();
                },
          child: const Text('Insert fixture'),
        ),
      ),
  ], action: tag('SYNTHETIC'));
  Widget replay() => stack([
    box('Classroom recording', [
      if (d.local) ...[
        pair('Position', '${d.position} / ${d.tape.length} events'),
        Slider(
          value: d.position.toDouble(),
          max: d.tape.isEmpty ? 1 : d.tape.length.toDouble(),
          onChanged: (v) => d.seek(v.round()),
        ),
        Wrap(
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 10,
          runSpacing: 8,
          children: [
            FilledButton.icon(
              onPressed: d.toggle,
              icon: Icon(d.playing ? Icons.pause : Icons.play_arrow),
              label: Text(d.playing ? 'Pause' : 'Play'),
            ),
            for (final s in [1, 5, 10, 50])
              ChoiceChip(
                label: Text('$s×'),
                selected: d.speed == s,
                onSelected: (_) {
                  final running = d.playing;
                  if (running) d.toggle();
                  d.speed = s.toDouble();
                  if (running) d.toggle();
                  d.changed();
                },
              ),
            TextButton.icon(
              onPressed: () => setState(() => d.marks.add(d.position)),
              icon: const Icon(Icons.bookmark_add_outlined),
              label: const Text('Bookmark'),
            ),
          ],
        ),
        Wrap(
          spacing: 8,
          children: [
            for (final i in d.marks)
              ActionChip(label: Text('Event $i'), onPressed: () => d.seek(i)),
          ],
        ),
      ] else ...[
        secret('Admin token', admin),
        Wrap(
          children: [
            for (final op in ['start', 'stop'])
              TextButton(
                onPressed: () {
                  d.action(
                    'replay/$op',
                    admin.text,
                    body: op == 'start'
                        ? {'dataset_id': 'classroom', 'speed': d.speed}
                        : null,
                  );
                  admin.clear();
                },
                child: Text('$op server replay'),
              ),
          ],
        ),
        TextButton(
          onPressed: d.offline,
          child: const Text('Disconnect and scrub bundled recording'),
        ),
      ],
    ]),
    split(feed(), trend()),
  ]);
  Widget sources() {
    final counts = <String, int>{};
    for (final s in d.sessions.values) {
      counts.update(s.ip, (v) => v + 1, ifAbsent: () => 1);
    }
    return box('Source summary', [
      const Text(
        'Hashed identifiers • ASN and country unavailable',
        style: mono,
      ),
      if (counts.isEmpty) empty('No retained sources.'),
      for (final e in counts.entries) pair(e.key, '${e.value} sessions'),
    ]);
  }

  Widget settings() => split(
    box('Connection', [
      TextField(
        controller: endpoint,
        decoration: const InputDecoration(labelText: 'Athena origin'),
      ),
      const SizedBox(height: 14),
      secret('Read token', key),
      const SizedBox(height: 12),
      const Text(
        'Tokens stay in memory. Addresses are hashed by the service.',
        style: mono,
      ),
      const SizedBox(height: 14),
      FilledButton(
        onPressed: () {
          d.connect(endpoint.text.trim(), key.text.trim());
          key.clear();
        },
        child: const Text('Connect'),
      ),
      TextButton(onPressed: d.offline, child: const Text('Use offline replay')),
    ]),
    box('Display', [
      SwitchListTile(
        contentPadding: EdgeInsets.zero,
        title: const Text('Projector contrast'),
        value: widget.projector,
        onChanged: (v) => widget.appearance(v, widget.density),
      ),
      const Text('DENSITY', style: caption),
      Wrap(
        spacing: 6,
        children: [
          for (final (i, name) in ['Comfortable', 'Compact', 'Dense'].indexed)
            ChoiceChip(
              label: Text(name),
              selected: widget.density == i,
              onSelected: (_) => widget.appearance(widget.projector, i),
            ),
        ],
      ),
      if (!kIsWeb && defaultTargetPlatform == TargetPlatform.android) ...[
        SwitchListTile(
          title: const Text('Live priority alerts'),
          value: d.notifications,
          onChanged: (v) async {
            if (v) {
              await const MethodChannel('athena/alerts')
                  .invokeMethod<void>('permission');
            }
            d.notifications = v;
            d.changed();
          },
        ),
        pair('Minimum priority', '${d.threshold}%'),
        Slider(
          value: d.threshold.toDouble(),
          max: 100,
          divisions: 100,
          onChanged: (v) {
            d.threshold = v.round();
            d.changed();
          },
        ),
      ],
    ]),
  );
  @override
  Widget build(BuildContext context) {
    final compact = MediaQuery.sizeOf(context).width < 780;
    final child = switch (widget.page) {
      0 => stack([
        stats(),
        if (compact)
          queue()
        else
          split(stack([queue(), feed()]), stack([inspector(), trend()])),
      ]),
      1 => split(
        stack([feed(single: true), if (!compact) queue()]),
        inspector(full: true),
      ),
      2 => campaigns(),
      3 => lab(),
      4 => fixtures(),
      5 => replay(),
      6 => sources(),
      _ => settings(),
    };
    return SingleChildScrollView(
      padding: EdgeInsets.all(compact ? 12 : 24),
      child: child,
    );
  }
}
