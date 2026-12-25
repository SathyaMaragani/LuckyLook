// The real app against LuckyLook's real phone link (server.py). Run in mobile/: flutter test
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:luckylook/link.dart';
import 'package:luckylook/look.dart';
import 'package:luckylook/main.dart';
import 'package:luckylook/money.dart';
import 'package:luckylook/text.dart';

late Process server;
late Stream<String> lines;
late int port;

/// The app only talks to Tailscale addresses: here those lead to the server on this PC.
class ToServer extends HttpOverrides {
  @override
  HttpClient createHttpClient(SecurityContext? c) =>
      super.createHttpClient(c)..connectionFactory = (url, _, _) => Socket.startConnect('127.0.0.1', port);
}

Future<String> tell(String what) async {
  final next = lines.first;
  server.stdin.writeln(what);
  return next;
}

void main() {
  final binding = TestWidgetsFlutterBinding.ensureInitialized();
  late String code;

  setUpAll(() async {
    server = await Process.start('../.venv/Scripts/python.exe', ['test/server.py'], environment: {'PYTHONIOENCODING': 'utf-8'});
    server.stderr.transform(utf8.decoder).listen(stderr.write);
    lines = server.stdout.transform(utf8.decoder).transform(const LineSplitter()).asBroadcastStream();
    final first = (await lines.first).split(' ');
    port = int.parse(first[0]);
    code = first[1];
  });
  tearDownAll(() => server.kill());

  test('codes and addresses', () {
    expect(Offer.fromQr('luckylook:100.64.0.9:8770:ABCDEFGHJK')!.code, 'ABCDEFGHJK');
    expect(Offer.typed(' 100.64.0.9 ', 'abcde-fghjk')!.port, 8770);
    for (final bad in ['https://x.test', 'luckylook:192.168.1.5:8770:ABCDEFGHJK', 'luckylook:8.8.8.8:8770:ABCDEFGHJK', 'luckylook:100.64.0.9:0:ABCDEFGHJK', 'luckylook:100.64.0.9:8770:SHORT']) {
      expect(Offer.fromQr(bad), isNull, reason: bad);
    }
    expect(() => Pc('100.128.0.1', 8770, 'k', 'n'), throwsA(isA<LinkError>()));
    expect(Pc.load(Pc('100.64.0.9', 1, 'k', 'n').save())!.key, 'k');
    expect(Pc.load('rubbish'), isNull);
    expect(Answer.spans('a **b** `c`').length, 5);
  });

  testWidgets('pair, ask, allow, lose the connection, read the phone, get removed', (t) async {
    HttpOverrides.global = ToServer();
    String? saved;
    var sms = 'denied';
    var may = false, unlocks = 0;
    String? kept;
    final now = DateTime.now(), at = DateTime(now.year, now.month, now.day).millisecondsSinceEpoch + 60000;
    final inbox = <Map<String, Object>>[
      {'id': 1, 'at': at, 'text': 'Sent Rs.250.00\nFrom HDFC Bank A/C *1234\nTo SWIGGY\nOn 12/12/25\nRef 512345678901'},
      {'id': 2, 'at': at, 'text': 'Spent Rs.1,200 On HDFC Bank Card 5678 At QWERTY On 2025-12-12:10:20:30.Not You?'},
      {'id': 3, 'at': at, 'text': '123456 is your OTP for txn of Rs.9,999.00 at AMAZON on HDFC Bank card 5678.'},
      {'id': 4, 'at': at, 'text': 'Transaction alert for INR 40.00 on your account XX1234. -XYZ Bank'},
    ];
    final installs = <Object?>[], folder = Directory.systemTemp.createTempSync().path;
    binding.defaultBinaryMessenger.setMockMethodCallHandler(phone, (c) async => switch (c.method) {
          'load' => saved,
          'save' => saved = c.arguments,
          'name' => 'Test phone',
          'version' => 3,
          'folder' => folder,
          'mayInstall' => may,
          'allowInstall' => may = true,
          'install' => () { installs.add(c.arguments['quiet']); }(),
          'sms' => sms,
          'askSms' => sms,
          'health' => {'level': 64, 'charging': true, 'temp': 43.5, 'volt': 4100, 'cycles': 210, 'condition': 'Good', 'free': 5000000000, 'total': 128000000000, 'ramFree': 3000000000, 'ramTotal': 8000000000, 'up': 90000000, 'model': 'Test phone', 'android': '15', 'patch': '2026-12-01'},
          'loadMoney' => kept,
          'saveMoney' => kept = c.arguments,
          'unlock' => () { unlocks++; return true; }(),
          'messages' => [for (final m in inbox) if (m['id'] as int > c.arguments['after']) m],
          'message' => 'VM-HDFCBK\n\n${inbox.firstWhere((m) => m['id'] == c.arguments)['text']}',
          _ => null,
        });
    // real time passes for the server, then the screen is drawn again
    Future<void> until(Finder f, [String? why]) async {
      for (var i = 0; i < 150 && f.evaluate().isEmpty; i++) {
        await t.runAsync(() => Future.delayed(const Duration(milliseconds: 60)));
        await t.pump(const Duration(milliseconds: 60));
      }
      expect(f, findsWidgets, reason: why);
    }

    await t.pumpWidget(const App());
    await until(find.text('Connect to your PC'));
    await t.ensureVisible(find.text('Type it instead'));
    await t.tap(find.text('Type it instead'));
    await t.pump(const Duration(seconds: 1));
    await t.enterText(find.byType(TextField).at(0), '100.64.0.9:$port');
    await t.enterText(find.byType(TextField).at(1), code.toLowerCase());
    await t.ensureVisible(find.text('Connect'));
    await t.pump(const Duration(milliseconds: 300));
    await t.tap(find.text('Connect'));
    await until(find.text('Ask your PC…'), 'paired');
    expect(saved, contains('100.64.0.9'));

    await t.enterText(find.byType(TextField), 'delete it');
    await t.tap(find.byTooltip('Send'));
    await until(find.text('Allow'));
    expect(find.text('LuckyLook wants to delete old.log'), findsOneWidget);
    expect(await t.runAsync(() => tell('drop')), 'ok');  // the connection goes right when Allow is pressed
    await t.tap(find.text('Allow'));
    await until(find.text('✓ Allowed'));
    await until(find.textContaining('You asked: delete it (True)', findRichText: true));
    expect(find.textContaining('First', findRichText: true), findsNothing, reason: 'the streamed try is replaced');
    await until(find.byTooltip('Send'));

    await t.tap(find.byTooltip('Earlier chats'));
    await until(find.text('Yesterday'));
    await t.pump(const Duration(seconds: 1));
    await t.tap(find.text('Yesterday'));
    await until(find.text('old question'));

    await t.tap(find.text('This phone'));
    await until(find.text('64%'));
    expect(find.textContaining('The battery is hot'), findsOneWidget);
    expect(find.textContaining('tenth of the storage'), findsOneWidget);
    await until(find.text('5.0 GB free'));
    await t.dragUntilVisible(find.text('Message access'), find.byType(ListView).last, const Offset(0, -200));
    await t.pump(const Duration(seconds: 1));
    await t.tap(find.text('Message access'));
    await until(find.text('Allow message access'));
    await t.pump(const Duration(seconds: 1));
    await t.tap(find.text('Allow message access'));
    await until(find.text('Android held it back?'));
    sms = 'granted';
    binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await until(find.text('Allowed'));
    await t.pageBack();
    await t.pump(const Duration(seconds: 1));

    // money: nothing is read before the owner starts it; then only payments, each with its category
    expect(kept, isNull);
    await t.tap(find.text('Money'));
    await until(find.text('Find my transactions'));
    await t.ensureVisible(find.text('Find my transactions'));
    await t.pump(const Duration(milliseconds: 300));
    await t.tap(find.text('Find my transactions'));
    await until(find.text('₹1,450'));
    expect(kept, isNot(contains('9999')), reason: 'a code was kept');
    expect(find.text('1 message couldn’t be read'), findsOneWidget);
    expect(await t.runAsync(() => tell('money')), 'nothing', reason: 'the PC got something without being allowed');
    await t.dragUntilVisible(find.text('Qwerty'), find.byType(ListView).last, const Offset(0, -150));
    await t.pump(const Duration(milliseconds: 300));
    await t.tap(find.text('Qwerty'));
    await until(find.text('Education'));
    await t.pump(const Duration(seconds: 1));
    await t.tap(find.text('Education'));
    await t.pump(const Duration(milliseconds: 300));
    expect(ledger.byCategory(DateTime(now.year, now.month)), [('Education', 120000), ('Food', 25000)]);
    await t.ensureVisible(find.text('Don’t count this'));
    await t.tap(find.text('Don’t count this'));
    await t.pump(const Duration(milliseconds: 300));
    expect(ledger.spent(DateTime(now.year, now.month)), 25000);
    await t.tapAt(const Offset(200, 20));
    await t.pump(const Duration(seconds: 1));
    ledger.setTellPc(true);
    await t.runAsync(() => ledger.share(Pc.load(saved)!));
    expect(await t.runAsync(() => tell('money')), '- spent: ₹250 in 1 payments');
    ledger.setTellPc(false);
    await t.runAsync(() => ledger.share(Pc.load(saved)!));
    expect(await t.runAsync(() => tell('money')), 'nothing');
    expect(unlocks, 0);

    await t.tap(find.text('My PC'));
    await until(find.text('Connected'));
    expect(find.text('TEST-PC'), findsOneWidget);
    expect(await t.runAsync(() => tell('phones')), "[('Test phone', 64)]");

    // at rest it draws nothing at all (a phone draws the whole screen for every frame), and a touch wakes it
    for (var i = 0; i < 620; i++) {
      await t.pump(const Duration(milliseconds: 33));
    }
    expect(fx.resting, isTrue);
    expect(binding.hasScheduledFrame, isFalse, reason: 'something keeps drawing');
    await t.tap(find.text('TEST-PC'));
    expect(fx.resting, isFalse);

    // a newer build on the PC: fetched whole by itself, installed on a press, or without asking once the app is left
    expect(find.textContaining('is ready'), findsNothing);
    expect(await t.runAsync(() => tell('build')), 'ok');
    void state(List<AppLifecycleState> all) => all.forEach(binding.handleAppLifecycleStateChanged);
    state([AppLifecycleState.inactive, AppLifecycleState.resumed]);
    await until(find.text('LuckyLook 0.9 is ready'));
    expect(File('$folder/update.apk').lengthSync(), 100000);
    state([AppLifecycleState.inactive, AppLifecycleState.hidden, AppLifecycleState.paused, AppLifecycleState.hidden, AppLifecycleState.inactive, AppLifecycleState.resumed]);
    await t.pump();
    expect(installs, isEmpty, reason: 'not allowed yet');
    await t.tap(find.text('Update'));  // asks for Android's permission first
    await t.pump();
    await t.tap(find.text('Update'));
    await t.pump();
    state([AppLifecycleState.inactive, AppLifecycleState.hidden, AppLifecycleState.paused, AppLifecycleState.hidden, AppLifecycleState.inactive, AppLifecycleState.resumed]);
    await t.pump();
    expect(installs, [false, true]);

    expect(await t.runAsync(() => tell('remove')), 'ok');  // removed on the PC: the app is out
    binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await until(find.text('Connect to your PC'), 'removed');
    expect(saved, isNull);
    for (var i = 0; i < 20; i++) {
      await t.pump(const Duration(seconds: 3));  // (messages on the screen go, connections close)
    }
  });
}
