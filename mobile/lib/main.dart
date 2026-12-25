import 'dart:async';
import 'dart:io';
import 'dart:ui' show FrameTiming;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'link.dart';
import 'look.dart';
import 'money_page.dart';
import 'text.dart';

/// The Android side (MainActivity.kt): battery and storage, the QR scanner, the saved key and the message permission.
const phone = MethodChannel('luckylook');

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge);
  WidgetsBinding.instance.addTimingsCallback(pace.addAll);
  runApp(const App());
}

/// How long the last frames took, so the PC can say whether the app runs smoothly on this phone. Times only.
final pace = <FrameTiming>[];

Map<String, int> smoothness() {
  if (pace.length > 3000) pace.removeRange(0, pace.length - 3000);
  if (pace.length < 30) return {};
  int most(int Function(FrameTiming) f) => (pace.map(f).toList()..sort())[pace.length * 9 ~/ 10];  // 9 of 10 frames took at most this
  final got = {
    'frames': pace.length,
    'slow': pace.where((f) => f.buildDuration.inMicroseconds > 16600 || f.rasterDuration.inMicroseconds > 16600).length,
    'build': most((f) => f.buildDuration.inMicroseconds), 'raster': most((f) => f.rasterDuration.inMicroseconds),
  };
  pace.clear();
  return got;
}

class App extends StatelessWidget {
  const App({super.key});
  @override
  Widget build(BuildContext context) => MaterialApp(
        title: 'LuckyLook', debugShowCheckedModeBanner: false,
        theme: Skin.day.theme, darkTheme: Skin.night.theme,
        builder: (_, child) => Scene(child: child!),
        home: const Start(),
      );
}

void tell(BuildContext c, Object text) => ScaffoldMessenger.of(c).showSnackBar(SnackBar(content: Text('$text')));

class Start extends StatefulWidget {
  const Start({super.key});
  @override
  State<Start> createState() => _StartState();
}

class _StartState extends State<Start> {
  Pc? pc;
  bool ready = false;

  @override
  void initState() {
    super.initState();
    phone.invokeMethod<String>('load').catchError((_) => null).then((s) => setState(() {
          pc = Pc.load(s);
          ready = true;
        }));
  }

  Future<void> use(Pc? p) async {
    await phone.invokeMethod('save', p?.save());
    if (mounted) setState(() => pc = p);
  }

  @override
  Widget build(BuildContext context) => !ready
      ? const Scaffold()
      : pc == null
          ? PairScreen(onPaired: use)
          : Home(key: ValueKey(pc!.key), pc: pc!, onLeave: () => use(null));
}

// ---------- pairing ----------

class PairScreen extends StatefulWidget {
  const PairScreen({super.key, required this.onPaired});
  final Future<void> Function(Pc) onPaired;
  @override
  State<PairScreen> createState() => _PairScreenState();
}

class _PairScreenState extends State<PairScreen> {
  final address = TextEditingController(), code = TextEditingController();
  bool busy = false, typing = false;

  @override
  void dispose() {
    address.dispose();
    code.dispose();
    super.dispose();
  }

  Future<void> scan() async {
    try {
      final text = await phone.invokeMethod<String>('scan');
      if (text == null) return;
      final offer = Offer.fromQr(text);
      if (offer == null) throw LinkError("That isn't LuckyLook's code. It's in Settings › Phone on your PC.");
      await pair(offer);
    } on PlatformException catch (e) {
      if (mounted) tell(context, e.message ?? "The scanner didn't open. Type the code instead.");
    } catch (e) {
      if (mounted) tell(context, e);
    }
  }

  Future<void> pair(Offer? offer) async {
    if (offer == null) return tell(context, 'Check the address (like 100.101.102.103:8770) and the 10-letter code.');
    setState(() => busy = true);
    try {
      final name = await phone.invokeMethod<String>('name') ?? 'Phone';
      await widget.onPaired(await Pc.pair(offer, name));
    } catch (e) {
      if (mounted) tell(context, e);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = Skin.of(context);
    return Scaffold(
      body: SafeArea(
        child: SingleChildScrollView(padding: const EdgeInsets.fromLTRB(22, 12, 22, 28), child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          SizedBox(height: 250, child: Stack(alignment: Alignment.center, children: [const Core(size: 220), const Logo(74)])),
          const SizedBox(height: 14),
          Text('Connect to your PC', textAlign: TextAlign.center, style: display(context, 30)),
          const SizedBox(height: 10),
          Text('Your own AI, now in your pocket. Everything stays between this phone and your PC.', textAlign: TextAlign.center, style: TextStyle(color: s.dim, fontSize: 15, height: 1.45)),
          const SizedBox(height: 26),
          Btn(busy ? 'Connecting…' : 'Scan the code', icon: Icons.qr_code_scanner, primary: true, onTap: busy ? null : scan),
          const SizedBox(height: 10),
          Btn(typing ? 'Hide typing' : 'Type it instead', onTap: () => setState(() => typing = !typing)),
          if (typing) Rise(child: Padding(padding: const EdgeInsets.only(top: 14), child: Glass(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(controller: address, keyboardType: TextInputType.datetime, decoration: box(context, 'Address', '100.101.102.103:8770')),
            const SizedBox(height: 12),
            TextField(controller: code, textCapitalization: TextCapitalization.characters, autocorrect: false, decoration: box(context, 'Code', 'ABCDE-FGHJK')),
            const SizedBox(height: 14),
            Btn('Connect', primary: true, onTap: busy ? null : () => pair(Offer.typed(address.text, code.text))),
          ])))),
          const SizedBox(height: 22),
          const Glass(child: Column(children: [
            Step_('1', 'Install Tailscale on this phone, sign in with the same account as your PC, and turn it on.'),
            Step_('2', 'On your PC, open LuckyLook › Settings › Phone and switch on “LuckyLook on my phone”.'),
            Step_('3', 'Press “Show code” there, then scan it here.'),
          ])),
        ])),
      ),
    );
  }
}

class Step_ extends StatelessWidget {
  const Step_(this.n, this.text, {super.key});
  final String n, text;
  @override
  Widget build(BuildContext context) {
    final s = Skin.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Container(width: 26, height: 26, alignment: Alignment.center, decoration: BoxDecoration(shape: BoxShape.circle, color: s.tint, border: Border.all(color: s.accent.withValues(alpha: .4))), child: Text(n, style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: s.accent))),
        const SizedBox(width: 14),
        Expanded(child: Padding(padding: const EdgeInsets.only(top: 2), child: Text(text, style: TextStyle(height: 1.45, color: s.dim)))),
      ]),
    );
  }
}

// ---------- the three pages ----------

class Home extends StatefulWidget {
  const Home({super.key, required this.pc, required this.onLeave});
  final Pc pc;
  final Future<void> Function() onLeave;
  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> with WidgetsBindingObserver {
  int at = 0;
  Map<String, dynamic>? pcStatus, health;
  String pcError = '', sms = 'denied';
  File? update;  // a newer version of this app, downloaded and whole
  String updateName = '';
  bool fetching = false, chatting = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    phone.setMethodCallHandler((c) async {
      if (c.method == 'installSaid' && mounted) tell(context, c.arguments);
    });
    refresh();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    widget.pc.close();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState s) {
    if (s == AppLifecycleState.resumed) refresh();
    // left the app: the moment to update without getting in the way, if Android lets it through without asking
    if (s == AppLifecycleState.paused && update != null && !chatting) install(quiet: true);
  }

  /// Gets the PC's newer version of this app, if it has one. Installing waits for a button, or for the app to be left.
  Future<void> look(Map? app) async {
    if (app == null || fetching || update != null) return;
    fetching = true;
    try {
      if (app['version'] <= await phone.invokeMethod<int>('version')) return;
      final file = File('${await phone.invokeMethod<String>('folder')}/update.apk');
      if (await widget.pc.fetchApp(file) != app['size']) return;  // (built again meanwhile: next time)
      if (mounted) setState(() { update = file; updateName = '${app['name']}'; });
    } on LinkError catch (_) {  // next time
    } finally {
      fetching = false;
    }
  }

  Future<void> install({bool quiet = false}) async {
    if (await phone.invokeMethod<bool>('mayInstall') != true) {
      if (quiet) return;
      if (mounted) tell(context, 'Allow LuckyLook to install its updates, then come back.');
      await phone.invokeMethod('allowInstall');
      return;
    }
    await phone.invokeMethod('install', {'file': update!.path, 'quiet': quiet});
  }

  Future<void> refresh() async {
    try {
      final h = await phone.invokeMapMethod<String, dynamic>('health');
      final p = await phone.invokeMethod<String>('sms') ?? 'denied';
      if (mounted) setState(() { health = h; sms = p; });
    } on PlatformException catch (_) {}
    try {
      final got = await widget.pc.call('/hello');
      if (mounted) setState(() { pcStatus = got; pcError = ''; });
      unawaited(look(got['app']));
      final h = health;
      if (h != null) await widget.pc.call('/health', {for (final k in ['level', 'charging', 'temp', 'free', 'total', 'model', 'android']) k: h[k], ...smoothness()});
    } on LinkError catch (e) {
      if (mounted) setState(() { pcStatus = null; pcError = e.text; });
      if (e.unpaired) await widget.onLeave();
    }
  }

  Future<void> messages() async {
    await Navigator.push(context, MaterialPageRoute(builder: (_) => const MessagesPage()));
    await refresh();
  }

  void go(int i) {
    FocusScope.of(context).unfocus();
    setState(() => at = i);
    if (i > 0) refresh();
  }

  @override
  Widget build(BuildContext context) {
    final s = Skin.of(context);
    return Scaffold(
      body: SafeArea(
        child: Column(children: [
          if (update != null) Rise(child: Padding(padding: const EdgeInsets.fromLTRB(14, 8, 14, 0), child: Glass(
            pad: const EdgeInsets.fromLTRB(16, 8, 8, 8), edge: s.accent.withValues(alpha: .45),
            child: Row(children: [
              Icon(Icons.auto_awesome, size: 19, color: s.accent),
              const SizedBox(width: 12),
              Expanded(child: Text('LuckyLook $updateName is ready', style: const TextStyle(fontWeight: FontWeight.w600))),
              Btn('Update', primary: true, onTap: chatting ? null : install),
            ]),
          ))),
          Expanded(child: Stack(children: [
          Positioned.fill(child: IndexedStack(index: at, children: [
            ChatPage(pc: widget.pc, on: pcStatus != null, front: at == 0, onLeave: widget.onLeave, onBusy: (b) => setState(() => chatting = b)),
            MoneyPage(pc: widget.pc, sms: sms, front: at == 1, onSms: messages),
            RefreshIndicator(onRefresh: refresh, color: s.accent, backgroundColor: s.menu, child: PhonePage(health: health, sms: sms, onSms: messages)),
            RefreshIndicator(onRefresh: refresh, color: s.accent, backgroundColor: s.menu, child: PcPage(pc: widget.pc, status: pcStatus, error: pcError, front: at == 3, onLeave: widget.onLeave)),
          ])),
          Positioned(left: 14, right: 14, bottom: 10, child: Builder(builder: (c) => MediaQuery.viewInsetsOf(c).bottom > 0 ? const SizedBox() : RepaintBoundary(child: Dock(at: at, onGo: go)))),
          ])),
        ]),
      ),
    );
  }
}

/// What the dock covers at the bottom of a page (nothing while the keyboard is up: it hides then).
const dockRoom = dockRoomBelow;

class DockRoom extends StatelessWidget {
  const DockRoom({super.key});
  @override
  Widget build(BuildContext context) => SizedBox(height: MediaQuery.viewInsetsOf(context).bottom > 0 ? 2 : dockRoom - 10);
}

// ---------- chat ----------

/// One line of the conversation: a question, an answer, a step or an Allow request.
class Item {
  Item(this.kind, this.text, {this.id = '', this.job = '', this.title = ''});
  final String kind, id, job, title;
  String text;
  bool? ok;
  bool sending = false;
  Widget? _view;
  String _of = '';

  /// Its answer, laid out once: the same widget again unless the text grew.
  Widget get view {
    if (_view == null || _of != text) {
      _of = text;
      _view = RepaintBoundary(child: SelectionArea(child: Answer(text)));
    }
    return _view!;
  }
}

class ChatPage extends StatefulWidget {
  const ChatPage({super.key, required this.pc, required this.on, required this.front, required this.onLeave, required this.onBusy});
  final bool on, front;  // the PC answers; this is the page being looked at
  final void Function(bool) onBusy;
  final Pc pc;
  final Future<void> Function() onLeave;
  @override
  State<ChatPage> createState() => _ChatPageState();
}

class _ChatPageState extends State<ChatPage> {
  final input = TextEditingController(), items = <Item>[];
  String chat = '', job = '';
  bool busy = false, lost = false;
  StreamSubscription? listening;

  @override
  void initState() {
    super.initState();
    pickUp();
  }

  @override
  void dispose() {
    listening?.cancel();
    fx.mood(busy: false, asking: false);
    input.dispose();
    super.dispose();
  }

  /// A question that was still running when the app was closed goes on here.
  Future<void> pickUp() async {
    try {
      final running = (await widget.pc.call('/hello'))['running'] as List;
      if (running.isEmpty || busy || !mounted) return;
      await open(running.last['chat']);
      follow(running.last['job']);
    } on LinkError catch (_) {}  // (My PC says what's wrong)
  }

  Future<void> open(String id) async {
    final got = await widget.pc.call('/chat', {'chat': id});
    if (!mounted) return;
    setState(() {
      chat = id;
      items.clear();
      for (final t in got['turns']) {
        items..add(Item('q', t['q']))..add(Item('a', t['a']));
      }
    });
  }

  Future<void> send() async {
    final text = input.text.trim();
    if (text.isEmpty || busy) return;
    setState(() { busy = true; items.add(Item('q', text)); });
    input.clear();
    try {
      final got = await widget.pc.call('/ask', {'text': text, 'chat': chat});
      chat = got['chat'];
      follow(got['job']);
    } on LinkError catch (e) {
      if (!mounted) return;
      setState(() { busy = false; items.removeLast(); });
      input.text = text;
      tell(context, e);
      if (e.unpaired) widget.onLeave();
    }
  }

  void follow(String id) {
    if (!mounted) return;
    Item? answer;
    setState(() { busy = true; job = id; });
    widget.onBusy(true);
    fx.mood(busy: true);
    listening = widget.pc.events(id, onLost: (l) { if (mounted && l != lost) setState(() => lost = l); }).listen((e) {
      if (!mounted) return;
      setState(() {
        switch (e['kind']) {
          case 'text':
            if (answer == null) items.add(answer = Item('a', ''));
            answer!.text += e['text'];
          case 'answer':  // the whole of it, instead of what was streamed
            if ('${e['text']}'.trim().isEmpty) break;
            items.remove(answer);
            items.add(answer = Item('a', e['text']));
          case 'step':
            items.add(Item('step', e['text']));
          case 'note':
            items.add(Item('note', e['text']));
          case 'allow':
            items.add(Item('allow', e['text'] ?? '', id: e['id'], job: id, title: e['title']));
            fx.mood(asking: true);
            HapticFeedback.mediumImpact();
          case 'decided':
            for (final i in items.where((i) => i.id == e['id'])) { i.ok = e['ok']; }
            fx.mood(asking: false);
        }
      });
    }, onError: (e) {
      if (!mounted) return;
      done();
      tell(context, e);
      if (e is LinkError && e.unpaired) widget.onLeave();
    }, onDone: done, cancelOnError: true);
  }

  void done() {
    fx.mood(busy: false, asking: false);
    if (!mounted) return;
    setState(() { busy = lost = false; job = ''; });
    widget.onBusy(false);
  }

  Future<void> decide(Item i, bool ok) async {
    setState(() => i.sending = true);
    try {
      final got = await widget.pc.call('/decide', {'job': i.job, 'id': i.id, 'ok': ok});
      if (got['ok'] != true && mounted) tell(context, 'Too late: it was already answered or timed out.');
    } on LinkError catch (e) {
      if (mounted) tell(context, e);
    }
    if (mounted) setState(() => i.sending = false);
  }

  Future<void> earlier() async {
    try {
      final chats = (await widget.pc.call('/chats'))['chats'] as List;
      if (!mounted) return;
      final s = Skin.of(context);
      final id = await showModalBottomSheet<String>(
          context: context, backgroundColor: Colors.transparent, barrierColor: s.base.withValues(alpha: .55), isScrollControlled: true,
          builder: (c) => SafeArea(child: Padding(padding: const EdgeInsets.all(12), child: ConstrainedBox(
                constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(c).height * .7),
                child: Glass(radius: 28, colour: s.menu, pad: const EdgeInsets.fromLTRB(10, 20, 10, 10), child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Padding(padding: const EdgeInsets.fromLTRB(12, 0, 12, 12), child: Text('Earlier chats', style: display(c, 22))),
                  if (chats.isEmpty) Padding(padding: const EdgeInsets.fromLTRB(12, 0, 12, 16), child: Text('No saved chats yet', style: TextStyle(color: s.dim))),
                  Flexible(child: ListView(shrinkWrap: true, children: [
                    for (final x in chats) Press(onTap: () => Navigator.pop(c, x['id']), child: Container(
                      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 13),
                      decoration: BoxDecoration(borderRadius: BorderRadius.circular(14), color: x['id'] == chat ? s.tint : null),
                      child: Row(children: [
                        Icon(x['pinned'] == true ? Icons.push_pin_outlined : Icons.chat_bubble_outline, size: 18, color: x['pinned'] == true ? s.accent : s.faint),
                        const SizedBox(width: 14),
                        Expanded(child: Text(x['title'], maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 15))),
                      ]),
                    )),
                  ])),
                ])),
              ))));
      if (id != null && !busy) await open(id);
    } on LinkError catch (e) {
      if (mounted) tell(context, e);
    }
  }

  Widget line(BuildContext context, Item i, bool last) {
    final s = Skin.of(context);
    switch (i.kind) {
      case 'q':
        return Align(alignment: Alignment.centerRight, child: Container(
          margin: const EdgeInsets.fromLTRB(52, 18, 0, 10), padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 11),
          decoration: BoxDecoration(
            borderRadius: const BorderRadius.only(topLeft: Radius.circular(20), topRight: Radius.circular(20), bottomLeft: Radius.circular(20), bottomRight: Radius.circular(6)),
            gradient: LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [s.accent.withValues(alpha: .24), s.deep.withValues(alpha: .24)]), border: Border.all(color: s.accent.withValues(alpha: .28)),
          ),
          child: Text(i.text, style: TextStyle(color: s.fg, fontSize: 15, height: 1.4, fontWeight: FontWeight.w500)),
        ));
      case 'a':
        return Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: i.view);
      case 'allow':
        final open = i.ok == null && busy;
        return Padding(padding: const EdgeInsets.symmetric(vertical: 10), child: Glass(
          colour: open ? s.ask : null, edge: open ? s.orange.withValues(alpha: .55) : null,
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Icon(open ? Icons.shield_outlined : i.ok == true ? Icons.check_circle_outline : Icons.block, size: 21, color: open ? s.orange : i.ok == true ? s.green : s.faint),
              const SizedBox(width: 12),
              Expanded(child: Text('LuckyLook wants to ${i.title}', style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 15.5, height: 1.35))),
            ]),
            if (i.text.isNotEmpty) Container(
              width: double.infinity, margin: const EdgeInsets.only(top: 12), padding: const EdgeInsets.all(12), constraints: const BoxConstraints(maxHeight: 220),
              decoration: BoxDecoration(color: s.base.withValues(alpha: .45), borderRadius: BorderRadius.circular(12)),
              child: SingleChildScrollView(child: Text(i.text, style: TextStyle(color: s.dim, height: 1.45, fontSize: 13.5))),
            ),
            const SizedBox(height: 14),
            if (!open) Text(i.ok == true ? '✓ Allowed' : 'Not allowed', style: TextStyle(color: i.ok == true ? s.green : s.dim, fontWeight: FontWeight.w600, fontSize: 13))
            else Row(children: [
              Expanded(child: Btn('Deny', onTap: i.sending ? null : () => decide(i, false))),
              const SizedBox(width: 10),
              Expanded(child: Btn('Allow', primary: true, colour: s.orange, onTap: i.sending ? null : () => decide(i, true))),
            ]),
          ]),
        ));
      case 'note':
        return Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [Icon(Icons.error_outline, size: 17, color: s.red), const SizedBox(width: 10), Expanded(child: Text(i.text, style: TextStyle(fontSize: 13.5, height: 1.4, color: s.red)))]));
      default:
        final running = busy && last;
        return Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Row(children: [
          Container(
            width: 18, height: 18, alignment: Alignment.center, decoration: BoxDecoration(shape: BoxShape.circle, color: running ? null : s.tint),
            child: running ? Spin(s.accent) : Icon(Icons.check, size: 12, color: s.accent),
          ),
          const SizedBox(width: 11),
          Expanded(child: Text(i.text, maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 13, color: s.dim))),
        ]));
    }
  }

  static const ideas = [('What’s eating my disk?', Icons.donut_large), ('Is my PC healthy?', Icons.favorite_border), ('What was I working on yesterday?', Icons.history), ('Find my resume', Icons.search)];

  Widget hero(BuildContext context) {
    final s = Skin.of(context);
    return LayoutBuilder(builder: (context, room) {
      final ball = (room.maxHeight - 330).clamp(0.0, 250.0);
      return SingleChildScrollView(padding: const EdgeInsets.symmetric(horizontal: 20), child: ConstrainedBox(
        constraints: BoxConstraints(minHeight: room.maxHeight),
        child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
          if (ball > 90) Core(size: ball, active: widget.front),
          const SizedBox(height: 18),
          Text('What can I find for you?', textAlign: TextAlign.center, style: display(context, 27)),
          const SizedBox(height: 9),
          Text('Ask about your PC from anywhere. Every action asks you here first.', textAlign: TextAlign.center, style: TextStyle(color: s.dim, height: 1.45)),
          const SizedBox(height: 22),
          for (final (n, (text, icon)) in ideas.indexed) Rise(n: n, child: Padding(padding: const EdgeInsets.only(bottom: 8), child: Press(
            onTap: () { input.text = text; send(); },
            child: Glass(radius: 16, pad: const EdgeInsets.symmetric(horizontal: 16, vertical: 13), child: Row(children: [Icon(icon, size: 18, color: s.accent), const SizedBox(width: 13), Expanded(child: Text(text, style: const TextStyle(fontSize: 14.5))), Icon(Icons.north_east, size: 15, color: s.faint)])),
          ))),
        ]),
      ));
    });
  }

  @override
  Widget build(BuildContext context) {
    final s = Skin.of(context), waiting = busy && items.isNotEmpty && items.last.kind == 'q';
    return Column(children: [
      Padding(padding: const EdgeInsets.fromLTRB(20, 8, 12, 4), child: Row(children: [
        const Logo(30),
        const SizedBox(width: 11),
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('LuckyLook', style: display(context, 18)),
          const SizedBox(height: 3),
          Row(children: [
            Lamp(widget.on && !lost ? s.green : s.orange),
            const SizedBox(width: 7),
            Flexible(child: Text(lost ? 'Reconnecting…' : widget.on ? widget.pc.name : 'Not connected', maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 12, color: s.dim))),
          ]),
        ])),
        RoundBtn(Icons.history, 'Earlier chats', onTap: busy ? null : earlier),
        RoundBtn(Icons.edit_outlined, 'New chat', onTap: busy ? null : () => setState(() { chat = ''; items.clear(); })),
      ])),
      if (lost) Rise(child: Padding(padding: const EdgeInsets.fromLTRB(16, 6, 16, 0), child: Glass(radius: 14, pad: const EdgeInsets.symmetric(horizontal: 14, vertical: 11), child: Row(children: [
        SizedBox.square(dimension: 15, child: Spin(s.orange)),
        const SizedBox(width: 12),
        const Expanded(child: Text('Lost the connection to your PC. Trying again…', style: TextStyle(fontSize: 13.5))),
      ])))),
      Expanded(
        child: items.isEmpty ? hero(context) : ListView.builder(
          reverse: true, padding: const EdgeInsets.fromLTRB(20, 8, 20, 16), itemCount: items.length + (waiting ? 1 : 0),
          itemBuilder: (c, n) {
            if (waiting && n == 0) return Padding(padding: const EdgeInsets.symmetric(vertical: 6), child: Row(children: [Core(size: 34, swirl: true, active: widget.front), const SizedBox(width: 12), Text('Thinking…', style: TextStyle(color: s.dim))]));
            final i = items.length - 1 - n + (waiting ? 1 : 0);
            return line(c, items[i], i == items.length - 1);
          },
        ),
      ),
      Padding(padding: const EdgeInsets.fromLTRB(14, 6, 14, 8), child: Glass(
        solid: true, radius: 24, pad: const EdgeInsets.fromLTRB(18, 5, 5, 5), edge: s.edgeHi,
        child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
          Expanded(child: TextField(
            controller: input, minLines: 1, maxLines: 5, textCapitalization: TextCapitalization.sentences, style: const TextStyle(fontSize: 15.5, height: 1.35),
            decoration: InputDecoration(hintText: 'Ask your PC…', hintStyle: TextStyle(color: s.faint), isDense: true, border: InputBorder.none, contentPadding: const EdgeInsets.symmetric(vertical: 13)),
          )),
          const SizedBox(width: 6),
          RoundBtn(
            busy ? Icons.stop_rounded : Icons.arrow_upward_rounded, busy ? 'Stop' : 'Send', primary: true,
            onTap: busy ? (job.isEmpty ? null : () => widget.pc.call('/stop', {'job': job}).then((_) {}, onError: (Object e) { if (context.mounted) tell(context, e); })) : send,
          ),
        ]),
      )),
      const DockRoom(),
    ]);
  }
}

// ---------- this phone ----------

String gb(num bytes) => '${(bytes / 1e9).toStringAsFixed(bytes < 1e10 ? 1 : 0)} GB';

class PhonePage extends StatelessWidget {
  const PhonePage({super.key, required this.health, required this.sms, required this.onSms});
  final Map<String, dynamic>? health;
  final String sms;
  final VoidCallback onSms;

  @override
  Widget build(BuildContext context) {
    final h = health, s = Skin.of(context);
    if (h == null) return ListView(children: [Padding(padding: const EdgeInsets.all(32), child: Text("This phone's details couldn't be read. Pull down to try again.", style: TextStyle(color: s.dim)))]);
    final num level = h['level'], temp = h['temp'], free = h['free'], total = h['total'], ramFree = h['ramFree'], ramTotal = h['ramTotal'];
    final up = Duration(milliseconds: h['up']), charging = h['charging'] == true;
    final warnings = [
      if (temp >= 42) 'The battery is hot. Take it off the charger and let it cool.',
      if (h['condition'] != 'Good' && h['condition'] != 'Unknown') 'Android says the battery is: ${h['condition']}.',
      if (free < total * 0.1) 'Less than a tenth of the storage is free.',
      if (level <= 15 && !charging) 'The battery is low.',
    ];
    Color of(num used) => used > .9 ? s.red : used > .75 ? s.orange : s.accent;  // as the PC's rings
    return ListView(padding: const EdgeInsets.fromLTRB(16, 10, 16, dockRoom), children: [
      Padding(padding: const EdgeInsets.fromLTRB(4, 0, 4, 14), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('${h['model']}', style: display(context, 26)),
        const SizedBox(height: 5),
        Row(children: [
          Lamp(warnings.isEmpty ? s.green : s.orange),
          const SizedBox(width: 8),
          Text(warnings.isEmpty ? 'All good' : warnings.length == 1 ? '1 thing to look at' : '${warnings.length} things to look at', style: TextStyle(color: s.dim)),
        ]),
      ])),
      for (final w in warnings) Padding(padding: const EdgeInsets.only(bottom: 10), child: Glass(
        radius: 18, pad: const EdgeInsets.all(14), colour: s.ask, edge: s.orange.withValues(alpha: .45),
        child: Row(children: [Icon(Icons.warning_amber_rounded, size: 20, color: s.orange), const SizedBox(width: 12), Expanded(child: Text(w, style: const TextStyle(height: 1.4)))]),
      )),
      Rise(child: Glass(pad: const EdgeInsets.all(20), child: Row(children: [
        Semantics(label: 'Battery $level percent', excludeSemantics: true, child: Ring(
          part: level / 100, size: 132, width: 10, colour: level <= 15 && !charging ? s.red : charging ? s.green : null,
          child: Column(mainAxisSize: MainAxisSize.min, children: [Text('$level%', style: display(context, 32)), const SizedBox(height: 2), Text('Battery', style: TextStyle(fontSize: 12, color: s.dim))]),
        )),
        const SizedBox(width: 22),
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [Icon(charging ? Icons.bolt : Icons.battery_std, size: 18, color: charging ? s.green : s.dim), const SizedBox(width: 6), Flexible(child: Text(charging ? 'Charging' : 'On battery', style: const TextStyle(fontWeight: FontWeight.w600)))]),
          const SizedBox(height: 12),
          Small('Temperature', '${temp.toStringAsFixed(1)} °C', colour: temp >= 42 ? s.orange : null),
          Small('Condition', '${h['condition']}'),
        ])),
      ]))),
      const SizedBox(height: 12),
      Rise(n: 1, child: IntrinsicHeight(child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Expanded(child: Meter('Storage', Icons.sd_storage_outlined, 1 - free / total, '${gb(free)} free', 'of ${gb(total)}', of(1 - free / total))),
        const SizedBox(width: 12),
        Expanded(child: Meter('Memory', Icons.memory, 1 - ramFree / ramTotal, '${gb(ramFree)} free', 'of ${gb(ramTotal)}', of(1 - ramFree / ramTotal))),
      ]))),
      const SizedBox(height: 12),
      Rise(n: 2, child: Facts({
        if ((h['cycles'] ?? -1) > 0) 'Charge cycles': '${h['cycles']}',
        'Voltage': '${(h['volt'] / 1000).toStringAsFixed(2)} V',
        'Android': '${h['android']}',
        'Security update': '${h['patch']}',
        'Running for': up.inDays > 0 ? '${up.inDays} d ${up.inHours % 24} h' : '${up.inHours} h ${up.inMinutes % 60} min',
      })),
      const SizedBox(height: 12),
      Rise(n: 3, child: Press(onTap: onSms, child: Glass(child: Row(children: [
        Icon(Icons.sms_outlined, color: s.accent),
        const SizedBox(width: 16),
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Message access', style: TextStyle(fontWeight: FontWeight.w600, fontSize: 15)),
          const SizedBox(height: 3),
          Text(sms == 'granted' ? 'Allowed. The Money page finds your spending with it.' : 'Not allowed. The Money page needs it to find your spending.', style: TextStyle(color: s.dim, fontSize: 13, height: 1.4)),
        ])),
        Icon(Icons.chevron_right, color: s.faint),
      ])))),
    ]);
  }
}

class Small extends StatelessWidget {
  const Small(this.name, this.value, {super.key, this.colour});
  final String name, value;
  final Color? colour;
  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.only(bottom: 9), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(name, style: TextStyle(fontSize: 12, color: Skin.of(context).faint)),
        const SizedBox(height: 1),
        Text(value, style: TextStyle(fontWeight: FontWeight.w600, color: colour)),
      ]));
}

class Meter extends StatelessWidget {
  const Meter(this.name, this.icon, this.used, this.value, this.more, this.colour, {super.key});
  final String name, value, more;
  final IconData icon;
  final double used;
  final Color colour;
  @override
  Widget build(BuildContext context) {
    final s = Skin.of(context);
    return Glass(pad: const EdgeInsets.all(16), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [Icon(icon, size: 17, color: s.dim), const SizedBox(width: 8), Flexible(child: Text(name, style: TextStyle(color: s.dim, fontSize: 13)))]),
      const SizedBox(height: 14),
      Center(child: Ring(part: used, size: 78, colour: colour == s.accent ? null : colour, child: Text('${(used * 100).round()}%', style: display(context, 17)))),
      const SizedBox(height: 14),
      Text(value, style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 15)),
      Text(more, style: TextStyle(color: s.faint, fontSize: 12.5)),
    ]));
  }
}

class Facts extends StatelessWidget {
  const Facts(this.facts, {super.key});
  final Map<String, String> facts;
  @override
  Widget build(BuildContext context) {
    final s = Skin.of(context);
    return Glass(pad: const EdgeInsets.symmetric(horizontal: 18, vertical: 6), child: Column(children: [
      for (final (n, f) in facts.entries.indexed) Container(
        padding: const EdgeInsets.symmetric(vertical: 12),
        decoration: BoxDecoration(border: n == 0 ? null : Border(top: BorderSide(color: s.edge))),
        child: Row(children: [Text(f.key, style: TextStyle(color: s.dim)), const SizedBox(width: 14), Expanded(child: Text(f.value, textAlign: TextAlign.end, style: const TextStyle(fontWeight: FontWeight.w600)))]),
      ),
    ]));
  }
}

// ---------- the message permission ----------

/// Android 15 and later hold back message access from apps that didn't come from a store, until the owner chooses
/// "Allow restricted settings" in the app's own page. This walks through it, and looks again on every return.
class MessagesPage extends StatefulWidget {
  const MessagesPage({super.key});
  @override
  State<MessagesPage> createState() => _MessagesPageState();
}

class _MessagesPageState extends State<MessagesPage> with WidgetsBindingObserver {
  String state = 'denied';
  bool asked = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    look();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState s) { if (s == AppLifecycleState.resumed) look(); }

  Future<void> look() async {
    final s = await phone.invokeMethod<String>('sms') ?? 'denied';
    if (mounted) setState(() => state = s);
  }

  Future<void> ask() async {
    final s = await phone.invokeMethod<String>('askSms') ?? 'denied';
    if (mounted) setState(() { state = s; asked = true; });
  }

  @override
  Widget build(BuildContext context) {
    final s = Skin.of(context), granted = state == 'granted';
    return Scaffold(
      body: SafeArea(child: ListView(padding: const EdgeInsets.fromLTRB(16, 6, 16, 28), children: [
        Row(children: [BackButton(color: s.fg), const SizedBox(width: 4), Expanded(child: Text('Message access', style: display(context, 21)))]),
        const SizedBox(height: 14),
        Glass(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Icon(Icons.lock_outline, color: s.accent, size: 26),
          const SizedBox(height: 14),
          Text('With this, the Money page finds your spending in the messages your bank sends. They’re read on this phone only and never leave it. Messages from people are skipped, and one-time codes are never kept.', style: TextStyle(color: s.dim, height: 1.5)),
        ])),
        const SizedBox(height: 14),
        if (granted) Rise(child: Glass(edge: s.green.withValues(alpha: .5), child: Row(children: [
          Icon(Icons.check_circle, color: s.green, size: 26),
          const SizedBox(width: 16),
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('Allowed', style: TextStyle(fontWeight: FontWeight.w600, fontSize: 16)),
            const SizedBox(height: 3),
            Text("Nothing more to do. You can take it back any time in this app's Android settings.", style: TextStyle(color: s.dim, height: 1.4, fontSize: 13.5)),
          ])),
        ])))
        else Btn('Allow message access', primary: true, onTap: ask),
        if (!granted && asked) Rise(child: Padding(padding: const EdgeInsets.only(top: 18), child: Glass(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const Text('Android held it back?', style: TextStyle(fontWeight: FontWeight.w600, fontSize: 16.5)),
          const SizedBox(height: 6),
          Text("That's normal for an app installed outside the Play Store. Lift it once for LuckyLook only:", style: TextStyle(color: s.dim, height: 1.45)),
          const SizedBox(height: 10),
          const Step_('1', 'Open LuckyLook’s page in Android settings with the button below.'),
          const Step_('2', 'Tap ⋮ at the top right, then “Allow restricted settings”, and confirm with your lock. (No ⋮ menu? Then it isn’t held back: go to step 3.)'),
          const Step_('3', 'There, open Permissions › SMS and choose Allow.'),
          const Step_('4', 'Come back here. It turns green by itself.'),
          const SizedBox(height: 14),
          Btn('Open LuckyLook’s Android settings', onTap: () => phone.invokeMethod('appInfo')),
        ])))),
      ])),
    );
  }
}

// ---------- my PC ----------

class PcPage extends StatelessWidget {
  const PcPage({super.key, required this.pc, required this.status, required this.error, required this.front, required this.onLeave});
  final Pc pc;
  final Map<String, dynamic>? status;
  final String error;
  final bool front;
  final Future<void> Function() onLeave;

  @override
  Widget build(BuildContext context) {
    final st = status, s = Skin.of(context), mode = '${st?['mode'] ?? ''}';
    final num? battery = st?['battery'];
    return ListView(padding: const EdgeInsets.fromLTRB(16, 10, 16, dockRoom), children: [
      SizedBox(height: 210, child: Stack(alignment: Alignment.center, children: [Core(size: 190, active: front), Icon(Icons.laptop_windows, size: 44, color: s.fg)])),
      const SizedBox(height: 12),
      Text(pc.name, textAlign: TextAlign.center, style: display(context, 26)),
      const SizedBox(height: 7),
      Row(mainAxisAlignment: MainAxisAlignment.center, children: [Lamp(st != null ? s.green : s.orange), const SizedBox(width: 8), Text(st != null ? 'Connected' : error.isEmpty ? 'Connecting…' : 'Not connected', style: TextStyle(color: s.dim))]),
      const SizedBox(height: 20),
      if (error.isNotEmpty) Glass(colour: s.ask, edge: s.orange.withValues(alpha: .45), child: Row(children: [Icon(Icons.cloud_off_outlined, color: s.orange), const SizedBox(width: 14), Expanded(child: Text(error, style: const TextStyle(height: 1.45)))])),
      if (st != null) ...[
        IntrinsicHeight(child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (battery != null) ...[
            Expanded(child: Glass(pad: const EdgeInsets.all(16), child: Column(children: [
              Ring(part: battery / 100, size: 84, colour: st['charging'] == true ? s.green : null, child: Text('$battery%', style: display(context, 19))),
              const SizedBox(height: 12),
              Text(st['charging'] == true ? 'Plugged in' : 'On battery', style: TextStyle(color: s.dim, fontSize: 13)),
            ]))),
            const SizedBox(width: 12),
          ],
          Expanded(child: Glass(pad: const EdgeInsets.all(16), child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
            Icon(switch (mode) { 'gaming' => Icons.sports_esports_outlined, 'eco' => Icons.eco_outlined, 'performance' => Icons.speed, _ => Icons.balance }, size: 34, color: s.accent),
            const SizedBox(height: 14),
            Text(mode.isEmpty ? '' : mode[0].toUpperCase() + mode.substring(1), style: display(context, 18)),
            const SizedBox(height: 5),
            Text('Power use', style: TextStyle(color: s.dim, fontSize: 13)),
          ]))),
        ])),
        const SizedBox(height: 12),
        Glass(child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Icon(Icons.today_outlined, color: s.accent),
          const SizedBox(width: 16),
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('Today', style: TextStyle(fontWeight: FontWeight.w600, fontSize: 15)),
            const SizedBox(height: 4),
            Text('${st['today']}', style: TextStyle(color: s.dim, height: 1.45)),
          ])),
        ])),
      ],
      const SizedBox(height: 18),
      Btn('Disconnect this phone', colour: s.red, onTap: () async {
        final yes = await showDialog<bool>(context: context, barrierColor: s.base.withValues(alpha: .6), builder: (c) => Dialog(
              backgroundColor: Colors.transparent, elevation: 0,
              child: Glass(radius: 28, colour: s.menu, pad: const EdgeInsets.all(22), child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('Disconnect from ${pc.name}?', style: display(c, 21)),
                const SizedBox(height: 12),
                Text('To use it again you’ll pair with a new code. Remove this phone in LuckyLook’s Settings › Phone on the PC too.', style: TextStyle(color: s.dim, height: 1.5)),
                const SizedBox(height: 20),
                Row(children: [
                  Expanded(child: Btn('Cancel', onTap: () => Navigator.pop(c, false))),
                  const SizedBox(width: 10),
                  Expanded(child: Btn('Disconnect', colour: s.red, onTap: () => Navigator.pop(c, true))),
                ]),
              ])),
            ));
        if (yes == true) await onLeave();
      }),
    ]);
  }
}
