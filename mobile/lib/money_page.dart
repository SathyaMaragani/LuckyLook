import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'bank.dart';
import 'link.dart';
import 'look.dart';
import 'money.dart';

const _phone = MethodChannel('luckylook');
const _names = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const _icons = {
  'Food': Icons.restaurant, 'Groceries': Icons.shopping_basket_outlined, 'Transport': Icons.directions_car_outlined, 'Shopping': Icons.shopping_bag_outlined, 'Bills': Icons.receipt_long_outlined,
  'Fun': Icons.movie_outlined, 'Health': Icons.favorite_border, 'Education': Icons.school_outlined, 'Cash': Icons.payments_outlined, 'People': Icons.person_outline, 'Other': Icons.more_horiz,
};
IconData iconOf(String k) => _icons[k] ?? Icons.more_horiz;

/// A sheet of glass from below, clear of the keyboard.
Future<T?> sheet<T>(BuildContext context, WidgetBuilder child) {
  final s = Skin.of(context);
  return showModalBottomSheet<T>(
    context: context, backgroundColor: Colors.transparent, barrierColor: s.base.withValues(alpha: .55), isScrollControlled: true,
    builder: (c) => SafeArea(child: Padding(
      padding: EdgeInsets.fromLTRB(12, 12, 12, 12 + MediaQuery.viewInsetsOf(c).bottom),
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(c).height * .8),  // (room to tap beside it, which closes it)
        child: Glass(radius: 28, colour: s.menu, pad: const EdgeInsets.fromLTRB(20, 22, 20, 18), child: SingleChildScrollView(child: child(c))),
      ),
    )),
  );
}

class MoneyPage extends StatefulWidget {
  const MoneyPage({super.key, required this.pc, required this.sms, required this.front, required this.onSms});
  final Pc pc;
  final String sms;
  final bool front;
  final Future<void> Function() onSms;
  @override
  State<MoneyPage> createState() => _MoneyPageState();
}

class _MoneyPageState extends State<MoneyPage> with WidgetsBindingObserver {
  DateTime month = DateTime(DateTime.now().year, DateTime.now().month);
  bool open = false, asking = false;
  String only = '';  // a category, to see just its payments
  DateTime? left;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    ledger.addListener(show);
    if (!ledger.loaded) {
      ledger.load().catchError((_) {}).then((_) => begin());
    } else {
      WidgetsBinding.instance.addPostFrameCallback((_) => begin());
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    ledger.removeListener(show);
    super.dispose();
  }

  void show() { if (mounted) setState(() {}); }

  @override
  void didUpdateWidget(MoneyPage old) {
    super.didUpdateWidget(old);
    if (widget.front && !old.front) WidgetsBinding.instance.addPostFrameCallback((_) => begin());
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState s) {
    if (s == AppLifecycleState.paused) left = DateTime.now();
    if (s == AppLifecycleState.resumed && !asking) {
      if (left != null && DateTime.now().difference(left!).inSeconds > 60) open = false;  // away for a minute: locked again
      begin();
    }
  }

  Future<void> begin() async {
    if (!mounted || !ledger.loaded || !ledger.started) return;
    if (widget.sms == 'granted') {
      try {
        await ledger.scan();
      } on PlatformException catch (_) {}  // (the permission was taken back: what was found before is still here)
    }
    ledger.share(widget.pc).catchError((_) {});  // the PC is off: next time
    if (mounted && widget.front && !open) unlock();
  }

  Future<void> unlock() async {
    if (!ledger.lock) return setState(() => open = true);
    if (asking) return;
    asking = true;
    final ok = await _phone.invokeMethod<bool>('unlock').catchError((_) => false) ?? false;
    asking = false;
    if (mounted) setState(() => open = ok);
  }

  Future<void> start() async {
    if (widget.sms != 'granted') await widget.onSms();
    if (await _phone.invokeMethod<String>('sms') != 'granted') return;
    ledger.started = true;
    ledger.changed();
    open = true;
    try {
      await ledger.scan();
    } on PlatformException catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message ?? "The messages couldn't be read.")));
    }
  }

  // ---------- the sheets ----------

  void details(Txn t) => sheet(context, (c) => StatefulBuilder(builder: (c, redraw) {
        final s = Skin.of(c), own = t.id.startsWith('own:'), kind = ledger.list.where((x) => x.id == t.id).firstOrNull?.kind ?? t.kind;
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('${t.out ? '' : '+ '}${rupees(t.amount)}', style: display(c, 34).copyWith(color: t.out ? null : s.green)),
          const SizedBox(height: 6),
          Text(t.who == '' ? (t.out ? 'Payment' : 'Money in') : t.who, style: const TextStyle(fontSize: 16.5, fontWeight: FontWeight.w600)),
          const SizedBox(height: 4),
          Text([when(t.at, year: true), if (t.account != '') '${t.card ? 'Card' : 'Account'} ••${t.account}', if (own) 'Added by you'].join('  ·  '), style: TextStyle(color: s.dim, height: 1.5)),
          if (t.out && kind == '') ...[
            const SizedBox(height: 18),
            Text(t.who == '' ? 'What was it for?' : 'What was it for? This counts for every payment to ${t.who}.', style: TextStyle(color: s.dim, height: 1.4)),
            const SizedBox(height: 10),
            Wrap(spacing: 7, runSpacing: 7, children: [for (final k in categories) Pick(k, on: ledger.category(t) == k, onTap: () { ledger.kinds[Ledger.keyOf(t)] = k; ledger.changed(); redraw(() {}); })]),
          ],
          const SizedBox(height: 18),
          Btn(kind == 'own' ? 'Count it as ${t.out ? 'spending' : 'income'}' : 'Don’t count this', onTap: () { ledger.marks[t.id] = kind == 'own' ? 'count' : 'own'; ledger.changed(); redraw(() {}); }),
          if (!own) Padding(padding: const EdgeInsets.only(top: 9), child: Btn('Show the message', onTap: () => message(int.parse(t.id.substring(4))))),
          if (own) Padding(padding: const EdgeInsets.only(top: 9), child: Btn('Delete', colour: s.red, onTap: () { Navigator.pop(c); ledger.remove(t.id); })),
        ]);
      }));

  Future<void> message(int id) async {
    final text = await _phone.invokeMethod<String>('message', id).catchError((_) => null);
    if (mounted) sheet(context, (c) => SelectableText(text ?? 'That message isn’t on this phone any more.', style: const TextStyle(fontSize: 15, height: 1.5)));
  }

  void add() {
    final amount = TextEditingController(), who = TextEditingController();
    var kind = 'Other', income = false, day = DateTime.now();
    sheet(context, (c) => StatefulBuilder(builder: (c, redraw) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('Add by hand', style: display(c, 22)),
          const SizedBox(height: 16),
          Row(children: [Expanded(child: Pick('Spent', on: !income, onTap: () => redraw(() => income = false))), const SizedBox(width: 8), Expanded(child: Pick('Received', on: income, onTap: () => redraw(() => income = true)))]),
          const SizedBox(height: 12),
          TextField(controller: amount, autofocus: true, keyboardType: const TextInputType.numberWithOptions(decimal: true), decoration: box(c, 'Amount in rupees', '250')),
          const SizedBox(height: 10),
          TextField(controller: who, textCapitalization: TextCapitalization.words, decoration: box(c, income ? 'From' : 'Where', 'Canteen')),
          const SizedBox(height: 12),
          if (!income) Wrap(spacing: 7, runSpacing: 7, children: [for (final k in categories) Pick(k, on: kind == k, onTap: () => redraw(() => kind = k))]),
          const SizedBox(height: 12),
          Btn(when(day, clock: false, year: true), icon: Icons.today_outlined, onTap: () async {
            final d = await showDatePicker(context: c, initialDate: day, firstDate: DateTime(2020), lastDate: DateTime.now());
            if (d != null) redraw(() => day = DateTime(d.year, d.month, d.day, 12));
          }),
          const SizedBox(height: 9),
          Btn('Add', primary: true, onTap: () {
            final n = double.tryParse(amount.text.replaceAll(',', '').trim());
            if (n == null || n <= 0 || n > 1e9) return;
            ledger.add((n * 100).round(), who.text.trim(), kind, day, out: !income);
            Navigator.pop(c);
          }),
        ])));
  }

  void setup() {
    final budget = TextEditingController(text: ledger.budget == 0 ? '' : '${ledger.budget ~/ 100}');
    sheet(context, (c) => StatefulBuilder(builder: (c, redraw) {
          final s = Skin.of(c);
          Widget option(String name, String more, bool on, void Function(bool) set) => Padding(padding: const EdgeInsets.symmetric(vertical: 10), child: MergeSemantics(child: Row(children: [
                Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Text(name, style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 15)), const SizedBox(height: 3), Text(more, style: TextStyle(color: s.dim, fontSize: 13, height: 1.4))])),
                const SizedBox(width: 12),
                Switch(value: on, activeTrackColor: s.accent, onChanged: (v) => redraw(() => set(v))),
              ])));
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text('Money settings', style: display(c, 22)),
            const SizedBox(height: 16),
            TextField(controller: budget, keyboardType: TextInputType.number, decoration: box(c, 'Monthly budget in rupees', 'None'), onChanged: (t) { ledger.budget = ((int.tryParse(t.replaceAll(',', '').trim()) ?? 0).clamp(0, 1000000000)) * 100; ledger.changed(); }),
            const SizedBox(height: 10),
            option('Lock this page', 'Asks for your fingerprint or the phone’s lock.', ledger.lock, (v) async {
              if (!v && await _phone.invokeMethod<bool>('unlock') != true) return;
              ledger.lock = v;
              ledger.changed();
              if (c.mounted) redraw(() {});
            }),
            option('Ask about it in chat', 'Your PC keeps the amounts, names and dates of the last year, never the messages, so its AI can answer “how much did I spend on food?”. Off: the PC forgets them.', ledger.tellPc, (v) {
              ledger.setTellPc(v);
              ledger.share(widget.pc).catchError((Object e) {
                if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$e It’s sent the next time your PC answers.')));
              });
            }),
          ]);
        }));
  }

  void unread() => sheet(context, (c) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Couldn’t read these', style: display(c, 22)),
        const SizedBox(height: 8),
        Text('They look like payments, but it wasn’t clear what happened, so nothing was counted. Add the ones that matter by hand.', style: TextStyle(color: Skin.of(c).dim, height: 1.45)),
        const SizedBox(height: 14),
        for (final id in ledger.unsure.toList().reversed.take(30)) FutureBuilder(future: _phone.invokeMethod<String>('message', id), builder: (c, got) => got.data == null ? const SizedBox() : Padding(padding: const EdgeInsets.only(bottom: 10), child: Glass(radius: 14, pad: const EdgeInsets.all(13), child: Text(got.data!, style: const TextStyle(fontSize: 13.5, height: 1.45))))),
        const SizedBox(height: 4),
        Btn('Clear the list', onTap: () { ledger.unsure.clear(); ledger.changed(); Navigator.pop(c); }),
      ]));

  static String when(DateTime d, {bool clock = true, bool year = false}) {
    final now = DateTime.now(), days = DateTime(now.year, now.month, now.day).difference(DateTime(d.year, d.month, d.day)).inDays;
    final day = days == 0 ? 'Today' : days == 1 ? 'Yesterday' : '${d.day} ${_names[d.month - 1].substring(0, 3)}${year || d.year != now.year ? ' ${d.year}' : ''}';
    return clock ? '$day, ${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')}' : day;
  }

  // ---------- the page ----------

  Widget cover(IconData icon, String title, String text, String button, VoidCallback onTap, {List<Widget> more = const []}) => LayoutBuilder(builder: (context, room) => SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(20, 10, 20, dockRoomBelow),
        child: ConstrainedBox(constraints: BoxConstraints(minHeight: (room.maxHeight - dockRoomBelow - 10).clamp(0, double.infinity)), child: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          SizedBox(height: 180, child: Stack(alignment: Alignment.center, children: [Core(size: 165, active: widget.front), Icon(icon, size: 42, color: Skin.of(context).fg)])),
          const SizedBox(height: 14),
          Text(title, textAlign: TextAlign.center, style: display(context, 27)),
          const SizedBox(height: 10),
          Text(text, textAlign: TextAlign.center, style: TextStyle(color: Skin.of(context).dim, height: 1.5)),
          const SizedBox(height: 20),
          ...more,
          Btn(button, primary: true, onTap: onTap),
        ])),
      ));

  @override
  Widget build(BuildContext context) {
    final s = Skin.of(context);
    if (!ledger.loaded) return const SizedBox();
    if (!ledger.started) {
      return cover(Icons.account_balance_wallet_outlined, 'Where does it go?', 'LuckyLook can find your spending in the messages your bank sends you.', 'Find my transactions', start, more: [
        const Glass(child: Column(children: [
          _Promise(Icons.phone_android, 'Read on this phone only. No message leaves it.'),
          _Promise(Icons.person_off_outlined, 'Messages from people are skipped, and one-time codes are never kept.'),
          _Promise(Icons.visibility_outlined, 'It only reads. It can’t pay or send anything.'),
        ])),
        const SizedBox(height: 16),
      ]);
    }
    if (!open) return cover(Icons.lock_outline, 'Locked', 'Your transactions open with your fingerprint or the phone’s lock.', 'Unlock', unlock);

    final now = DateTime.now(), spent = ledger.spent(month), got = ledger.received(month), kinds = ledger.byCategory(month), current = month.year == now.year && month.month == now.month;
    final rows = ledger.month(month).where((t) => only == '' || ledger.category(t) == only && Ledger.counts(t) != 0).toList(), ahead = current ? ledger.ahead(now).take(4).toList() : const [];
    final part = ledger.budget == 0 ? 0.0 : spent / ledger.budget, colour = part > 1 ? s.red : part > .8 ? s.orange : null;
    final head = <Widget>[
      Padding(padding: const EdgeInsets.fromLTRB(4, 0, 0, 12), child: Row(children: [
        Expanded(child: Text('Money', style: display(context, 26))),
        RoundBtn(Icons.add, 'Add by hand', onTap: add),
        RoundBtn(Icons.tune, 'Money settings', onTap: setup),
      ])),
      Glass(pad: const EdgeInsets.fromLTRB(8, 8, 8, 20), child: Column(children: [
        Row(children: [
          RoundBtn(Icons.chevron_left, 'Month before', onTap: () => setState(() { month = DateTime(month.year, month.month - 1); only = ''; })),
          Expanded(child: Text('${_names[month.month - 1]}${month.year == now.year ? '' : ' ${month.year}'}', textAlign: TextAlign.center, style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 15.5))),
          RoundBtn(Icons.chevron_right, 'Month after', onTap: current ? null : () => setState(() { month = DateTime(month.year, month.month + 1); only = ''; })),
        ]),
        const SizedBox(height: 10),
        Padding(padding: const EdgeInsets.symmetric(horizontal: 14), child: Row(children: [
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('Spent', style: TextStyle(color: s.dim, fontSize: 13)),
            const SizedBox(height: 3),
            FittedBox(fit: BoxFit.scaleDown, alignment: Alignment.centerLeft, child: Text(rupees(spent, cents: false), style: display(context, 38))),
            const SizedBox(height: 8),
            Text('${rupees(got, cents: false)} received', style: TextStyle(color: s.green, fontSize: 13.5, fontWeight: FontWeight.w600)),
            if (ledger.budget > 0) Padding(padding: const EdgeInsets.only(top: 6), child: Text(spent <= ledger.budget ? '${rupees(ledger.budget - spent, cents: false)} left of ${rupees(ledger.budget, cents: false)}' : '${rupees(spent - ledger.budget, cents: false)} over your budget', style: TextStyle(color: colour ?? s.dim, fontSize: 13.5))),
          ])),
          if (ledger.budget > 0) const SizedBox(width: 14),
          if (ledger.budget > 0) Ring(part: part, size: 92, width: 8, colour: colour, child: Text('${(part * 100).round()}%', style: display(context, 19))),
        ])),
      ])),
      if (ledger.scanning) Padding(padding: const EdgeInsets.only(top: 12), child: Row(children: [const SizedBox(width: 6), SizedBox.square(dimension: 15, child: CircularProgressIndicator(strokeWidth: 2, color: s.accent)), const SizedBox(width: 12), Expanded(child: Text('Looking through your bank messages…', style: TextStyle(color: s.dim)))])),
      if (widget.sms != 'granted') Padding(padding: const EdgeInsets.only(top: 12), child: Press(onTap: widget.onSms, child: Glass(colour: s.ask, edge: s.orange.withValues(alpha: .45), pad: const EdgeInsets.all(14), child: Row(children: [Icon(Icons.sms_failed_outlined, color: s.orange, size: 20), const SizedBox(width: 12), const Expanded(child: Text('Message access is off, so new payments aren’t found.')), Icon(Icons.chevron_right, color: s.faint)])))),
      if (kinds.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 12), child: Glass(pad: const EdgeInsets.symmetric(horizontal: 6, vertical: 8), child: Column(children: [
        for (final (k, n) in kinds) Press(
          onTap: () => setState(() => only = only == k ? '' : k),
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
            decoration: BoxDecoration(borderRadius: BorderRadius.circular(16), color: only == k ? s.tint : null),
            child: Row(children: [
              Icon(iconOf(k), size: 20, color: s.accent),
              const SizedBox(width: 14),
              Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Row(children: [Expanded(child: Text(k, style: const TextStyle(fontWeight: FontWeight.w500))), Text(rupees(n, cents: false), style: const TextStyle(fontWeight: FontWeight.w600))]),
                const SizedBox(height: 7),
                Bar(n / kinds.first.$2),
              ])),
            ]),
          ),
        ),
      ]))),
      if (ahead.isNotEmpty) ...[
        const _Head('Coming up'),
        Glass(pad: const EdgeInsets.symmetric(horizontal: 18, vertical: 6), child: Column(children: [
          for (final (n, a) in ahead.indexed) Container(
            padding: const EdgeInsets.symmetric(vertical: 12), decoration: BoxDecoration(border: n == 0 ? null : Border(top: BorderSide(color: s.edge))),
            child: Row(children: [Expanded(child: Text(a.who, maxLines: 1, overflow: TextOverflow.ellipsis)), Text(when(a.next, clock: false), style: TextStyle(color: s.dim, fontSize: 13)), const SizedBox(width: 14), Text(rupees(a.amount, cents: false), style: const TextStyle(fontWeight: FontWeight.w600))]),
          ),
        ])),
      ],
      if (ledger.unsure.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 12), child: Press(onTap: unread, child: Glass(pad: const EdgeInsets.all(14), child: Row(children: [Icon(Icons.help_outline, size: 20, color: s.orange), const SizedBox(width: 12), Expanded(child: Text(ledger.unsure.length == 1 ? '1 message couldn’t be read' : '${ledger.unsure.length} messages couldn’t be read')), Icon(Icons.chevron_right, color: s.faint)])))),
      _Head(only == '' ? 'Payments' : only),
      if (rows.isEmpty) Padding(padding: const EdgeInsets.symmetric(horizontal: 6), child: Text(ledger.scanning ? '' : 'Nothing found for this month.', style: TextStyle(color: s.dim))),
    ];
    return ListView.builder(
      padding: const EdgeInsets.fromLTRB(16, 10, 16, dockRoomBelow),
      itemCount: head.length + rows.length,
      itemBuilder: (c, n) {
        if (n < head.length) return head[n];
        final t = rows[n - head.length], first = n == head.length || rows[n - head.length - 1].at.day != t.at.day, none = t.kind == 'own';
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (first) Padding(padding: const EdgeInsets.fromLTRB(6, 12, 6, 4), child: Text(when(t.at, clock: false), style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600, color: s.faint))),
          Press(onTap: () => details(t), child: Padding(padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 9), child: Row(children: [
            Container(width: 40, height: 40, decoration: BoxDecoration(borderRadius: BorderRadius.circular(13), color: s.layer, border: Border.all(color: s.edge)), child: Icon(none ? Icons.swap_horiz : t.out ? iconOf(ledger.category(t)) : Icons.south_west, size: 19, color: none ? s.faint : t.out ? s.accent : s.green)),
            const SizedBox(width: 13),
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(t.who == '' ? (t.out ? 'Payment' : 'Money in') : t.who, maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontWeight: FontWeight.w500, fontSize: 15, color: none ? s.dim : null)),
              const SizedBox(height: 2),
              Text(none ? 'Not counted' : t.kind == 'back' ? 'Refund' : t.out ? ledger.category(t) : 'Received', style: TextStyle(fontSize: 12.5, color: s.faint)),
            ])),
            const SizedBox(width: 10),
            Text('${t.out ? '' : '+'}${rupees(t.amount)}', style: TextStyle(fontWeight: FontWeight.w600, fontSize: 15, color: none ? s.dim : t.out ? null : s.green)),
          ]))),
        ]);
      },
    );
  }
}

const dockRoomBelow = 88.0;

class _Head extends StatelessWidget {
  const _Head(this.text);
  final String text;
  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.fromLTRB(6, 22, 6, 8), child: Text(text, style: display(context, 18)));
}

class _Promise extends StatelessWidget {
  const _Promise(this.icon, this.text);
  final IconData icon;
  final String text;
  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: Row(children: [Icon(icon, size: 20, color: Skin.of(context).accent), const SizedBox(width: 14), Expanded(child: Text(text, style: TextStyle(color: Skin.of(context).dim, height: 1.4)))]));
}

/// How much of the largest: a thin bar.
class Bar extends StatelessWidget {
  const Bar(this.part, {super.key});
  final double part;
  @override
  Widget build(BuildContext context) {
    final s = Skin.of(context);
    return ClipRRect(borderRadius: BorderRadius.circular(3), child: SizedBox(height: 5, child: Stack(children: [
      Positioned.fill(child: ColoredBox(color: s.layer)),
      FractionallySizedBox(widthFactor: part.clamp(.015, 1).toDouble(), child: DecoratedBox(decoration: BoxDecoration(borderRadius: BorderRadius.circular(3), gradient: LinearGradient(colors: [s.deep, s.accent])), child: const SizedBox.expand())),
    ])));
  }
}

/// One of a few choices.
class Pick extends StatelessWidget {
  const Pick(this.text, {super.key, required this.on, required this.onTap});
  final String text;
  final bool on;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) {
    final s = Skin.of(context);
    return Semantics(selected: on, child: Press(onTap: onTap, child: Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(borderRadius: BorderRadius.circular(13), color: on ? s.tint : s.layer, border: Border.all(color: on ? s.accent : s.edge)),
      child: Text(text, textAlign: TextAlign.center, style: TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5, color: on ? s.accent : s.dim)),
    )));
  }
}
