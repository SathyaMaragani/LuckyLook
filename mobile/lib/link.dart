import 'dart:async';
import 'dart:convert';
import 'dart:io';

/// What the PC said no with, in words for the screen.
class LinkError implements Exception {
  LinkError(this.text, [this.code = 0]);
  final String text;
  final int code;
  bool get unpaired => code == 401;
  @override
  String toString() => text;
}

/// The address and one-time code from LuckyLook's Settings › Phone.
class Offer {
  Offer(this.host, this.port, this.code);
  final String host, code;
  final int port;

  /// From the QR: luckylook:100.x.y.z:8770:CODE
  static Offer? fromQr(String text) {
    final p = text.trim().split(':');
    return p.length == 4 && p[0] == 'luckylook' ? typed('${p[1]}:${p[2]}', p[3]) : null;
  }

  static Offer? typed(String address, String code) {
    final p = address.trim().split(':');
    final port = p.length == 2 ? int.tryParse(p[1]) : 8770;
    final clean = code.toUpperCase().replaceAll(RegExp('[^A-Z0-9]'), '');
    return p.length > 2 || port == null || port < 1 || port > 65535 || clean.length != 10 || !Pc.tailscale(p[0]) ? null : Offer(p[0], port, clean);
  }
}

/// The paired PC. Everything goes through Tailscale, which encrypts it: other addresses are refused, so the key
/// can't be sent over a network without that.
class Pc {
  Pc(this.host, this.port, this.key, this.name, {bool local = false}) {
    if (!local && !tailscale(host)) throw LinkError("That isn't a Tailscale address.");
  }
  final String host, key, name;
  final int port;
  final _http = HttpClient()..connectionTimeout = const Duration(seconds: 8);

  /// 100.64.0.0/10, where Tailscale's own addresses are.
  static bool tailscale(String host) {
    final ip = InternetAddress.tryParse(host);
    return ip != null && ip.type == InternetAddressType.IPv4 && ip.rawAddress[0] == 100 && ip.rawAddress[1] >= 64 && ip.rawAddress[1] < 128;
  }

  static Future<Pc> pair(Offer o, String phone, {bool local = false}) async {
    final first = Pc(o.host, o.port, '', '', local: local);
    try {
      final got = await first.call('/pair', {'code': o.code, 'name': phone});
      return Pc(o.host, o.port, got['key'], got['pc'], local: local);
    } finally {
      first.close();
    }
  }

  void close() => _http.close(force: true);

  String save() => jsonEncode({'host': host, 'port': port, 'key': key, 'name': name});
  static Pc? load(String? saved) {
    try {
      final s = jsonDecode(saved!);
      return Pc(s['host'], s['port'], s['key'], s['name']);
    } catch (_) {
      return null;
    }
  }

  Future<Map<String, dynamic>> call(String path, [Map<String, dynamic> body = const {}]) async {
    try {
      final r = await _http.post(host, port, path);
      final data = utf8.encode(jsonEncode(body));
      r.headers.set('Authorization', 'Bearer $key');
      r.headers.contentType = ContentType.json;
      r.contentLength = data.length;
      r.add(data);
      final a = await r.close().timeout(const Duration(seconds: 40));
      final got = jsonDecode(await a.transform(utf8.decoder).join().timeout(const Duration(seconds: 40))) as Map<String, dynamic>;
      if (a.statusCode != 200) throw LinkError('${got['error'] ?? 'The PC said no.'}', a.statusCode);
      return got;
    } on LinkError {
      rethrow;
    } on FormatException {
      throw LinkError("The PC's answer made no sense. Is LuckyLook up to date?");
    } catch (_) {
      throw LinkError("Can't reach your PC. Check that it's on, LuckyLook is running, and Tailscale is connected on both.");
    }
  }

  /// The app file the PC has, into [to]. Returns how many bytes came.
  Future<int> fetchApp(File to) async {
    try {
      final r = await _http.post(host, port, '/app');
      r.headers.set('Authorization', 'Bearer $key');
      r.contentLength = 2;
      r.write('{}');
      final a = await r.close().timeout(const Duration(seconds: 40));
      if (a.statusCode != 200) throw LinkError("The PC didn't give the new version.", a.statusCode);
      await a.timeout(const Duration(seconds: 40)).pipe(to.openWrite());
      return await to.length();
    } on LinkError {
      rethrow;
    } catch (_) {
      throw LinkError('The download of the new version broke off.');
    }
  }

  /// Everything that happens to a question, in order and each event once, also across lost connections. Ends with the
  /// job; an error the PC itself gave (removed phone, question gone) ends it too.
  Stream<Map<String, dynamic>> events(String job, {void Function(bool lost)? onLost}) async* {
    var after = 0, wait = 1;
    while (true) {
      final Map<String, dynamic> got;
      try {
        got = await call('/events', {'job': job, 'after': after});
        wait = 1;
        onLost?.call(false);
      } on LinkError catch (e) {
        if (e.code >= 400 && e.code < 500) rethrow;
        onLost?.call(true);
        await Future.delayed(Duration(seconds: wait));
        wait = wait < 15 ? wait * 2 : 15;
        continue;
      }
      for (final e in got['events'] as List) {
        after = e['n'];
        yield Map<String, dynamic>.from(e);
        if (e['kind'] == 'done') return;
      }
    }
  }
}
