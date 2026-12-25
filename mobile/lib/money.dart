// Spending found in bank messages. Everything is read, worked out and kept on this phone, encrypted; the PC gets the
// amounts, names and dates (never a message) only if the owner switches that on.
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

import 'bank.dart';
import 'link.dart';

const _phone = MethodChannel('luckylook');
const _rules = 1;  // raised when bank.dart reads better: then every message is read again

/// (on a thread of its own: the first time it's a year of messages)
List<(int, Object)> _readAll(List<(int, int, String)> all) =>
    [for (final (id, at, text) in all) (id, readMessage('sms:$id', text, DateTime.fromMillisecondsSinceEpoch(at)))];

class Ledger extends ChangeNotifier {
  bool loaded = false, started = false, tellPc = false, lock = true, scanning = false;
  int budget = 0, _last = 0;  // paise a month; the newest message looked at
  final _all = <String, Txn>{};
  final coming = <Coming>[];
  final kinds = <String, String>{};  // the owner's category for a name
  final marks = <String, String>{};  // the owner's word on one payment: 'own' (don't count it) or 'count'
  final unsure = <int>{};  // messages that look like a payment and couldn't be read
  List<Txn>? _list;
  String _sent = '';

  /// The payments, newest first: each once, with the owner's corrections.
  List<Txn> get list => _list ??= () {
        final got = settle([for (final t in _all.values) Txn.from(t.toJson())]);
        for (final t in got) {
          final m = marks[t.id];
          if (m != null) t.kind = m == 'own' ? 'own' : '';
        }
        return got.reversed.toList();
      }();

  /// What the owner's category is kept under: the name, or just this payment if it has none.
  static String keyOf(Txn t) => t.who == '' ? t.id : t.who.toLowerCase();
  String category(Txn t) => kinds[keyOf(t)] ?? categoryOf(t);

  Iterable<Txn> month(DateTime m) => list.where((t) => t.at.year == m.year && t.at.month == m.month);

  /// What a payment adds to the month's spending: refunds take away, moving money between own accounts is nothing.
  static int counts(Txn t) => t.kind == 'own' ? 0 : t.out ? t.amount : t.kind == 'back' ? -t.amount : 0;
  int spent(DateTime m) => month(m).fold(0, (n, t) => n + counts(t));
  int received(DateTime m) => month(m).fold(0, (n, t) => n + (!t.out && t.kind == '' ? t.amount : 0));

  List<(String, int)> byCategory(DateTime m) {
    final sums = <String, int>{};
    for (final t in month(m)) {
      if (counts(t) != 0) sums[category(t)] = (sums[category(t)] ?? 0) + counts(t);
    }
    return [for (final e in sums.entries) if (e.value > 0) (e.key, e.value)]..sort((a, b) => b.$2.compareTo(a.$2));
  }

  /// Bills messages speak of, and payments that come back every month.
  List<({String who, int amount, DateTime next})> ahead(DateTime now) {
    final today = DateTime(now.year, now.month, now.day), got = regular(list, now).where((r) => !r.next.isBefore(today)).toList();
    for (final c in coming) {
      if (c.day == null || c.day!.isBefore(today) || got.any((r) => r.amount == c.amount && r.next.difference(c.day!).inDays.abs() < 4)) continue;
      got.add((who: c.who == '' ? 'Bill' : c.who, amount: c.amount, next: c.day!));
    }
    return got..sort((a, b) => a.next.compareTo(b.next));
  }

  Future<void> load() async {
    try {
      final text = await _phone.invokeMethod<String>('loadMoney');
      if (text != null) {
        final j = jsonDecode(text) as Map;
        started = j['started'] ?? false;
        tellPc = j['tellPc'] ?? false;
        lock = j['lock'] ?? true;
        budget = j['budget'] ?? 0;
        _last = j['rules'] == _rules ? j['last'] ?? 0 : 0;
        for (final t in j['all'] ?? []) { _all[t['id']] = Txn.from(t); }
        for (final c in j['coming'] ?? []) { coming.add(Coming(c['who'], c['n'], c['day'] == null ? null : DateTime.fromMillisecondsSinceEpoch(c['day']), DateTime.fromMillisecondsSinceEpoch(c['at']))); }
        kinds.addAll(Map.from(j['kinds'] ?? {}));
        marks.addAll(Map.from(j['marks'] ?? {}));
        unsure.addAll(List<int>.from(j['unsure'] ?? []));
      }
    } finally {
      loaded = true;
      changed(save: false);
    }
  }

  void changed({bool save = true}) {
    _list = null;
    notifyListeners();
    if (save) keep();
  }

  Future<void> keep() => _phone.invokeMethod('saveMoney', jsonEncode({
        'started': started, 'tellPc': tellPc, 'lock': lock, 'budget': budget, 'last': _last, 'rules': _rules, 'kinds': kinds, 'marks': marks, 'unsure': unsure.toList(),
        'all': [for (final t in _all.values) t.toJson()],
        'coming': [for (final c in coming) {'who': c.who, 'n': c.amount, 'day': c.day?.millisecondsSinceEpoch, 'at': c.at.millisecondsSinceEpoch}],
      }));

  /// Looks at the messages that are new since the last time (the first time: those of the last 400 days).
  Future<void> scan() async {
    if (!loaded || !started || scanning) return;
    scanning = true;
    notifyListeners();
    try {
      final got = await _phone.invokeListMethod<Map>('messages', {'after': _last, 'days': 400}) ?? [];
      final read = await compute(_readAll, [for (final m in got) (m['id'] as int, m['at'] as int, m['text'] as String)]);
      if (_last == 0) {  // read again from the start: what was read before is replaced
        _all.removeWhere((id, _) => id.startsWith('sms:') && read.any((r) => 'sms:${r.$1}' == id));
        coming.clear();
        unsure.clear();
      }
      for (final (id, what) in read) {
        if (id > _last) _last = id;
        if (what is Txn) _all[what.id] = what;
        if (what is Coming) coming.add(what);
        if (what == Not.unsure) unsure.add(id);
      }
      final old = DateTime.now().subtract(const Duration(days: 60));
      coming.removeWhere((c) => c.at.isBefore(old));
      if (read.isNotEmpty) await keep();
    } finally {
      scanning = false;
      changed(save: false);
    }
  }

  void add(int amount, String who, String category, DateTime at, {bool out = true}) {
    final id = 'own:${DateTime.now().microsecondsSinceEpoch}';
    _all[id] = Txn(id: id, at: at, amount: amount, out: out, who: who);
    if (who != '' && category != categoryOf(_all[id]!)) kinds[who.toLowerCase()] = category;
    changed();
  }

  void remove(String id) {
    _all.remove(id);
    changed();
  }

  /// Gives the PC the last 13 months, for questions in chat, when something changed since the last time. Off: it forgets them.
  Future<void> share(Pc pc) async {
    if (!loaded) return;
    final now = DateTime.now(), from = DateTime(now.year, now.month - 12);
    final rows = !tellPc ? const <Map>[] : [
      for (final t in list)
        if (!t.at.isBefore(from)) {'id': t.id, 'at': t.at.millisecondsSinceEpoch ~/ 1000, 'n': t.amount, 'out': t.out, 'kind': t.kind, 'who': t.who, 'cat': t.out || t.kind == 'back' ? category(t) : 'Income'},
    ];
    final all = '$tellPc${jsonEncode(rows)}';
    if (all == _sent || !tellPc && _sent == '' && !_once) return;
    for (var i = 0; i == 0 || i < rows.length; i += 200) {
      await pc.call('/money', {'first': i == 0, 'on': tellPc, 'rows': rows.skip(i).take(200).toList()});
    }
    _once = false;
    _sent = all;
  }

  bool _once = false;
  void setTellPc(bool on) {
    tellPc = on;
    _once = true;  // (also to say that it's off now)
    changed();
  }
}

final ledger = Ledger();
