import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:web_socket_channel/web_socket_channel.dart';

import 'wire.dart';

Json decodeFrame(String input) => jsonDecode(input) as Json;

sealed class Link {}

class Offline extends Link {}

class Joining extends Link {}

class Online extends Link {}

class Stale extends Link {}

class Denied extends Link {}

class AthenaConnection extends ChangeNotifier {
  final sessions = <String, WireSession>{};
  final events = <String, WireEvent>{};
  final campaigns = <String, WireCampaign>{};
  final marks = <int>{};
  final history = <double>[];
  final _ranks = <String, int>{};
  void _triage(List<WireEntry> entries) {
    _ranks
      ..clear()
      ..addEntries(entries.map((e) => MapEntry(e.id, e.priorityRank)));
  }

  final http.Client _client = http.Client();
  WebSocketChannel? _channel;
  Timer? _timer, _retry, _watch, _paint;
  int _epoch = 0, _attempt = 0, _rate = 0;
  int? _seq;
  bool _disposed = false;
  Link link = Offline();
  String source = 'SYNTHETIC', endpoint = 'http://127.0.0.1:8001', message = '';
  String _token = '';
  String? selected, group;
  WireBudget? budget;
  WireEvaluation? evaluation;
  List<Json> tape = [];
  int position = 0;
  double speed = 1;
  bool notifications = false;
  int threshold = 80;
  DateTime _last = DateTime.now();
  bool get local => link is Offline;
  bool get playing => _timer?.isActive ?? false;
  List<WireSession> get ranked => sessions.values.toList()
    ..sort((a, b) {
      final order = (_ranks[a.id] ?? 1000).compareTo(_ranks[b.id] ?? 1000);
      if (order != 0) return order;
      final cmp = b.priority.compareTo(a.priority);
      return cmp != 0 ? cmp : b.lastSeen.compareTo(a.lastSeen);
    });
  WireSession? get focus => sessions[selected] ?? ranked.firstOrNull;
  String get status => switch (link) {
    Offline() => 'Offline replay',
    Joining() => 'Reconnecting',
    Online() => 'Connected',
    Stale() => 'Stale data',
    Denied() => 'Access denied',
  };
  void changed() {
    if (!_disposed) notifyListeners();
  }

  void schedule() {
    _paint ??= Timer(const Duration(milliseconds: 12), () {
      _paint = null;
      changed();
    });
  }

  Future<void> init() async {
    try {
      tape = (jsonDecode(
        await rootBundle.loadString('assets/classroom.json'),
      ) as List<dynamic>).cast<Json>();
      if (!_disposed && local) seek(tape.length);
    } catch (_) {
      message = 'Recording unavailable. Open Settings to connect.';
      changed();
    }
  }

  void _clear() {
    sessions.clear();
    events.clear();
    campaigns.clear();
    history.clear();
    _ranks.clear();
    budget = null;
    evaluation = null;
  }

  void _session(WireSession session) {
    final old = sessions.remove(session.id);
    sessions[session.id] = session;
    if (sessions.length > 256) sessions.remove(sessions.keys.first);
    history.add(session.priority);
    if (history.length > 120) history.removeAt(0);
    if (notifications &&
        !local &&
        session.source == 'LIVE' &&
        session.priority * 100 >= threshold &&
        (old == null || old.priority * 100 < threshold)) {
      _alert();
    }
  }

  Future<void> _alert() async {
    try {
      await const MethodChannel('athena/alerts').invokeMethod<void>('alert');
    } on PlatformException {
      message = 'Check notification permission.';
    } on MissingPluginException {
      message = 'Local notifications require Android.';
    }
  }

  void _event(WireEvent event) {
    events[event.id] = event;
    if (events.length > 500) events.remove(events.keys.first);
  }

  @visibleForTesting
  void sample(WireSession session, WireEvent event) {
    _session(session);
    _event(event);
    schedule();
  }

  void seek(int value) {
    if (!local) return;
    position = value.clamp(0, tape.length);
    _clear();
    for (final row in tape.take(position)) {
      _session(WireSession(row['session'] as Json));
      _event(WireEvent(row['event'] as Json));
    }
    final ids = sessions.values
        .map((s) => s.campaignId)
        .whereType<String>()
        .toSet();
    for (final id in ids) {
      final members = sessions.values.where((s) => s.campaignId == id);
      campaigns[id] = WireCampaign({
        'id': id,
        'source': 'SYNTHETIC',
        'fingerprint': 'fixture family',
        'first_seen': members.first.firstSeen,
        'last_seen': members.last.lastSeen,
        'members': members.map((s) => s.id).toList(),
      });
    }
    final used = sessions.values.where((s) => s.priority >= .5).length;
    budget = WireBudget({
      'target': 20,
      'used': used,
      'remaining': 20 - used,
      'day': '2026-01-01',
    });
    changed();
  }

  void toggle() {
    if (!local || tape.isEmpty) return;
    if (playing) {
      _timer?.cancel();
      changed();
      return;
    }
    if (position == tape.length) seek(0);
    _timer = Timer.periodic(Duration(milliseconds: (1000 / speed).round()), (
      timer,
    ) {
      if (position + 1 >= tape.length) timer.cancel();
      seek(position + 1);
    });
    changed();
  }

  void _close() {
    _epoch++;
    _retry?.cancel();
    _watch?.cancel();
    _timer?.cancel();
    unawaited(_channel?.sink.close());
    _channel = null;
  }

  void offline() {
    _close();
    _token = '';
    link = Offline();
    source = 'SYNTHETIC';
    message = '';
    _seq = null;
    selected = null;
    group = null;
    seek(tape.length);
  }

  static bool valid(String value) {
    final uri = Uri.tryParse(value);
    return uri != null &&
        uri.host.isNotEmpty &&
        uri.userInfo.isEmpty &&
        !uri.hasQuery &&
        !uri.hasFragment &&
        (uri.path.isEmpty || uri.path == '/') &&
        (uri.scheme == 'https' ||
            (uri.scheme == 'http' &&
                ['127.0.0.1', 'localhost', '::1'].contains(uri.host)));
  }

  Future<Json> request(
    String path, {
    String method = 'GET',
    String? credential,
    Json? data,
  }) async {
    final req = http.Request(method, Uri.parse('$endpoint/v2/$path'))
      ..followRedirects = false
      ..headers['Authorization'] = 'Bearer ${credential ?? _token}';
    if (data != null) {
      req.headers['Content-Type'] = 'application/json';
      req.body = jsonEncode(data);
    }
    final response = await http.Response.fromStream(
      await _client.send(req).timeout(const Duration(seconds: 6)),
    );
    if (response.statusCode != 200) {
      throw StateError('Request failed (${response.statusCode})');
    }
    return decodeFrame(response.body);
  }

  Future<void> action(
    String path,
    String key, {
    Json? body,
    String method = 'POST',
  }) async {
    if (link is! Online || key.length < 32) {
      message = 'Connect first and supply a scoped token.';
      changed();
      return;
    }
    final epoch = _epoch;
    try {
      final response = await request(
        path,
        credential: key,
        method: method,
        data: body,
      );
      if (epoch != _epoch) return;
      if (path.startsWith('inject/')) selected = WireLabel(response).sessionId;
      message = 'Request accepted • $path';
    } catch (_) {
      message = 'Action failed. Check scope and service mode.';
    }
    changed();
  }

  void connect(String address, String token) {
    if (!valid(address) || token.length < 32) {
      message = 'Use HTTPS or local loopback and a read token.';
      changed();
      return;
    }
    _close();
    _clear();
    _attempt = 0;
    _seq = null;
    selected = null;
    group = null;
    endpoint = address.replaceFirst(RegExp(r'/$'), '');
    _token = token;
    source = 'UNKNOWN';
    message = '';
    _join();
  }

  Future<void> _join() async {
    final epoch = ++_epoch;
    link = Joining();
    changed();
    try {
      final url = Uri.parse(endpoint).replace(
        scheme: endpoint.startsWith('https:') ? 'wss' : 'ws',
        path: '/v2/ws',
      );
      final socket = WebSocketChannel.connect(url);
      _channel = socket;
      await socket.ready.timeout(const Duration(seconds: 6));
      if (_epoch != epoch) return;
      socket.sink.add(
        jsonEncode({
          'type': 'hello',
          'protocol_version': '2',
          'token': _token,
          if (_seq != null) 'resume_from_seq': _seq,
        }),
      );
      _last = DateTime.now();
      _watch = Timer.periodic(const Duration(seconds: 1), (_) {
        final age = DateTime.now().difference(_last).inSeconds;
        if (age > 10) {
          link = Stale();
          changed();
        }
        if (age > 16) unawaited(socket.sink.close());
      });
      await for (final raw in socket.stream) {
        if (_epoch != epoch) return;
        final text = raw as String;
        final frame = (_rate > 30 || text.length > 4096)
            ? await compute(decodeFrame, text)
            : decodeFrame(text);
        if (_epoch != epoch) return;
        final now = DateTime.now();
        _rate = now.second == _last.second ? _rate + 1 : 1;
        _last = now;
        if (frame['type'] == 'error') {
          link = Denied();
          message = 'Check the read token and protocol version.';
          _watch?.cancel();
          changed();
          return;
        }
        if (frame['type'] == 'welcome') {
          _attempt = 0;
          link = Online();
          message = '';
          changed();
          continue;
        }
        final seq = frame['seq'] as int;
        if (frame['type'] != 'snapshot' && _seq != null && seq != _seq! + 1) {
          _seq = null;
          throw StateError('gap');
        }
        link = Online();
        switch (frame['type']) {
          case 'snapshot':
            final snap = WireStateFrame(frame).snapshot;
            _clear();
            source = snap.source;
            _triage(snap.queue);
            budget = snap.budget;
            final rows = await request('sessions?limit=100');
            final groups = await request('campaigns?limit=100');
            final summary = await request('eval/summary');
            if (_epoch != epoch) return;
            evaluation = WireEvaluation(summary);
            for (final s in WireSessions(rows).items.reversed) {
              sessions[s.id] = s;
              history.add(s.priority);
            }
            for (final c in WireCampaigns(groups).items) {
              campaigns[c.id] = c;
            }
            final recent = sessions.keys.toList().reversed.take(7).toSet();
            if (focus != null) recent.add(focus!.id);
            unawaited(Future.wait(recent.map(details)));
          case 'session_update':
            final s = WireSessionFrame(frame).session;
            source = s.source;
            _session(s);
          case 'event':
            _event(WireEventFrame(frame).event);
          case 'campaign_update':
            final c = WireCampaignFrame(frame).campaign;
            if (c.members.isEmpty) {
              campaigns.remove(c.id);
            } else {
              campaigns[c.id] = c;
            }
          case 'budget_update':
            budget = WireBudgetFrame(frame).budget;
          case 'triage_update':
            _triage(WireTriageFrame(frame).queue);
        }
        _seq = seq;
        schedule();
      }
    } catch (_) {
      if (_epoch == epoch) {
        message = 'Stream interrupted. Retrying automatically.';
      }
    }
    if (_epoch != epoch) return;
    _close();
    link = Joining();
    changed();
    _retry = Timer(
      Duration(
        milliseconds: 500 * (1 << min(_attempt++, 5)) + Random().nextInt(400),
      ),
      _join,
    );
  }

  Future<void> details(String id) async {
    if (local) return;
    final epoch = _epoch;
    try {
      final path = 'sessions/${Uri.encodeComponent(id)}';
      final s = WireSession(await request(path));
      final req = http.Request('GET', Uri.parse('$endpoint/v2/$path/events'))
        ..followRedirects = false
        ..headers['Authorization'] = 'Bearer $_token';
      final res = await http.Response.fromStream(
        await _client.send(req).timeout(const Duration(seconds: 6)),
      );
      final rows = (jsonDecode(res.body) as List<dynamic>).cast<Json>();
      if (epoch != _epoch) return;
      if (sessions.length < 256 || sessions.containsKey(id)) {
        sessions.putIfAbsent(id, () => s);
      }
      for (final row in rows) {
        _event(WireEvent(row));
      }
      changed();
    } catch (_) {
      if (epoch == _epoch) {
        message = 'Session detail unavailable.';
        changed();
      }
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _close();
    _paint?.cancel();
    _client.close();
    super.dispose();
  }
}
