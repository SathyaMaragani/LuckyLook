// LuckyLook's look, as on the PC (ui/style.css and FX in ui/chat.js): deep glass over a soft glow, and one living
// element, the particles. They drift, gather into a globe, swirl while it works, and turn amber when it asks.
//
// Any change on the screen makes the phone draw all of it again. So: the particles move on a timer of their own (30
// times a second, not at every one of the screen's 120), and stop when nobody is looking; and nothing here blurs what's
// behind it or draws blurred strokes, which cost the graphics chip the most.
import 'dart:async';
import 'dart:math';
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// The PC's colours, dark and light.
class Skin {
  const Skin._({
    required this.dark, required this.base, required this.fg, required this.dim, required this.faint, required this.panel, required this.layer,
    required this.edge, required this.edgeHi, required this.accent, required this.deep, required this.onAccent, required this.tint, required this.green,
    required this.orange, required this.red, required this.ask, required this.menu, required this.p1, required this.p2, required this.glows,
  });
  final bool dark;
  final Color base, fg, dim, faint, panel, layer, edge, edgeHi, accent, deep, onAccent, tint, green, orange, red, ask, menu, p1, p2;
  final List<Color> glows;

  static const night = Skin._(
    dark: true, base: Color(0xff080d18), fg: Color(0xffeef5fb), dim: Color(0xb8d6e6f5), faint: Color(0x8fc8dcf0), panel: Color(0x8c101828), layer: Color(0x14aad2ff),
    edge: Color(0x21aad2ff), edgeHi: Color(0x47aad7ff), accent: Color(0xff35c4ff), deep: Color(0xff2f74ff), onAccent: Color(0xff03131f), tint: Color(0x2435c4ff), green: Color(0xff3ddc97),
    orange: Color(0xffffb454), red: Color(0xffff5d5d), ask: Color(0xe0342510), menu: Color(0xf2141e31), p1: Color(0xff9fe6ff), p2: Color(0xff3f8cff),
    glows: [Color(0x59203fae), Color(0x4d6a2fb5), Color(0x47088a9e)],
  );
  static const day = Skin._(
    dark: false, base: Color(0xffecf3fa), fg: Color(0xff0f1c2b), dim: Color(0xcc1c3048), faint: Color(0xa61c3048), panel: Color(0x99ffffff), layer: Color(0x8cffffff),
    edge: Color(0x21143c6e), edgeHi: Color(0x3d143c6e), accent: Color(0xff0868c9), deep: Color(0xff0a4fb0), onAccent: Color(0xffffffff), tint: Color(0x1c0868c9), green: Color(0xff0b8a55),
    orange: Color(0xffb86200), red: Color(0xffcf2f2f), ask: Color(0xf2fff3de), menu: Color(0xf5fbfdff), p1: Color(0xff0868c9), p2: Color(0xff5b8fd6),
    glows: [Color(0x4d7fb2ff), Color(0x40c3a5ff), Color(0x4d86dfe8)],
  );
  static Skin of(BuildContext c) => Theme.of(c).brightness == Brightness.dark ? night : day;

  ThemeData get theme => ThemeData(
        brightness: dark ? Brightness.dark : Brightness.light,
        colorScheme: ColorScheme.fromSeed(seedColor: deep, brightness: dark ? Brightness.dark : Brightness.light, primary: accent, onPrimary: onAccent, surface: base, onSurface: fg, error: red),
        scaffoldBackgroundColor: Colors.transparent,
        splashFactory: NoSplash.splashFactory,
        highlightColor: Colors.transparent,
        textSelectionTheme: TextSelectionThemeData(cursorColor: accent, selectionColor: deep.withValues(alpha: .4), selectionHandleColor: accent),
        snackBarTheme: SnackBarThemeData(
          behavior: SnackBarBehavior.floating, backgroundColor: menu, elevation: 0, contentTextStyle: TextStyle(color: fg, fontSize: 14, height: 1.4),
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16), side: BorderSide(color: edgeHi)),
        ),
        pageTransitionsTheme: const PageTransitionsTheme(builders: {TargetPlatform.android: _Fade(), TargetPlatform.windows: _Fade()}),
      );
}

/// Pages are glass over one shared background, so the old one goes before the new one comes.
class _Fade extends PageTransitionsBuilder {
  const _Fade();
  @override
  Widget buildTransitions<T>(PageRoute<T> route, BuildContext context, Animation<double> a, Animation<double> b, Widget child) => FadeTransition(
        opacity: CurvedAnimation(parent: a, curve: const Interval(.35, 1, curve: Curves.easeOut)),
        child: FadeTransition(
          opacity: Tween(begin: 1.0, end: 0.0).animate(CurvedAnimation(parent: b, curve: const Interval(0, .35))),
          child: SlideTransition(position: Tween(begin: const Offset(0, .03), end: Offset.zero).animate(CurvedAnimation(parent: a, curve: Curves.easeOutCubic)), child: child),
        ),
      );
}

const soft = Cubic(.2, .8, .2, 1);

TextStyle display(BuildContext c, double size) =>
    TextStyle(fontSize: size, height: 1.15, fontWeight: FontWeight.w600, letterSpacing: -size * .022, color: Skin.of(c).fg);

// ---------- the particles ----------

class _Dot {
  _Dot(int i, int n, Random r)
      : x = r.nextDouble(), y = r.nextDouble(), dx = (r.nextDouble() - .5) * 9, dy = (r.nextDouble() - .5) * 9, ease = 3 + r.nextDouble() * 4, size = .7 + r.nextDouble() * 1.1,
        rank = (i * 61) % n, alt = i % 3 == 0 {
    uy = 1 - 2 * (i + .5) / n;  // evenly over a ball (Fibonacci)
    final w = sqrt(1 - uy * uy), a = i * 2.39996;
    ux = cos(a) * w;
    uz = sin(a) * w;
  }
  double x, y, vx = 0, vy = 0, f = 0, px = 0, py = 0, z = 0;
  final double dx, dy, ease, size;
  late final double ux, uy, uz;
  final int rank;
  final bool alt;
}

/// The one field of particles behind every page. A [Core] on the page in front is where they gather.
class Fx extends ChangeNotifier {
  Fx() {
    final r = Random(7);
    dots = List.generate(150, (i) => _Dot(i, 150, r));
    for (var i = 0; i < dots.length; i++) {  // the globe's lines: each dot to its two nearest
      final a = dots[i];
      double far(_Dot b) => (a.ux - b.ux) * (a.ux - b.ux) + (a.uy - b.uy) * (a.uy - b.uy) + (a.uz - b.uz) * (a.uz - b.uz);
      final near = [...dots]..sort((p, q) => far(p).compareTo(far(q)));
      for (final b in near.sublist(1, 3)) {
        if (i < dots.indexOf(b)) links.add((a, b));
      }
    }
  }
  late final List<_Dot> dots;
  final links = <(_Dot, _Dot)>[];
  final cores = <_CoreState>[];
  Size size = Size.zero;
  Offset at = Offset.zero;
  double r = 0, spin = 0, flat = 0, comet = 0, glow = 0, idle = 0, change = 9;
  bool still = false, shaped = false, swirl = false;
  bool _busy = false, _asking = false;
  bool get busy => _busy;
  bool get asking => _asking;

  void mood({bool? busy, bool? asking}) {
    _busy = busy ?? _busy;
    _asking = asking ?? _asking;
    wake();
  }

  VoidCallback? onWake;  // the scene's clock starts again

  void wake() {
    idle = 0;
    onWake?.call();
  }

  /// Nothing gathers and nobody touched it for a while: it rests, and so does the battery.
  bool get resting => idle > 15 && !_busy && glow < .01;

  void step(double s, Size now) {
    if (now != size) {
      for (final d in dots) {
        d.x = size.isEmpty ? d.x * now.width : d.x * now.width / size.width;
        d.y = size.isEmpty ? d.y * now.height : d.y * now.height / size.height;
      }
      size = now;
    }
    idle += s;
    change += s;
    final core = cores.where((c) => c.shows(size)).lastOrNull, goal = core?.where();
    if (goal == null && shaped) scatter(swirl ? 150 : 260);
    if (goal != null) {
      final k = shaped && r > 0 ? 1 - exp(-s * 7) : 1.0;  // glides from one place to the next
      at += (goal.center - at) * k;
      r += (goal.shortestSide / 2 - r) * k;
      swirl = core!.widget.swirl;
    }
    if (shaped != (goal != null)) change = 0;
    shaped = goal != null;
    spin += s * (shaped && swirl ? (asking ? .7 : 4.2) : .28);
    flat += ((shaped && swirl ? .62 : 0) - flat) * min(s * 4, 1);
    glow += ((busy ? 1 : 0) - glow) * min(s * 5, 1);
    comet += s / 3.6;
    final many = swirl ? 46 : 135, cs = cos(spin), sn = sin(spin), ct = cos(.38), st = sin(.38), slow = exp(-s * 1.7);
    for (final d in dots) {
      d.vx *= slow;
      d.vy *= slow;
      d.x = (d.x + (d.dx + d.vx) * s + 12) % (size.width + 24) - 12;
      d.y = (d.y + (d.dy + d.vy) * s + 12) % (size.height + 24) - 12;
      d.f += ((shaped && d.rank < many ? 1 : 0) - d.f) * min(s * d.ease, 1);
      final x = d.ux * cs - d.uz * sn, z = d.ux * sn + d.uz * cs, y = d.uy * (1 - flat), e = d.f * d.f * (3 - 2 * d.f);
      d.z = y * st + z * ct;
      d.px = d.x + (at.dx + x * r - d.x) * e;
      d.py = d.y + (at.dy + (y * ct - z * st) * r - d.y) * e;
    }
    notifyListeners();
  }

  void scatter(double force) {  // the gathered dots fly out from where they are
    final rnd = Random();
    for (final d in dots.where((d) => d.f > .3)) {
      final a = atan2(d.py - at.dy, d.px - at.dx) + rnd.nextDouble() - .5, v = force * (.5 + rnd.nextDouble() * 1.6);
      d..x = d.px..y = d.py..vx = cos(a) * v..vy = sin(a) * v..f = 0;
    }
  }
}

final fx = Fx();

/// Where the particles gather: a globe, or a small swirl while LuckyLook works. Takes room, draws nothing itself.
class Core extends StatefulWidget {
  const Core({super.key, required this.size, this.active = true, this.swirl = false});
  final double size;
  final bool active, swirl;
  @override
  State<Core> createState() => _CoreState();
}

class _CoreState extends State<Core> {
  @override
  void initState() {
    super.initState();
    fx..cores.add(this)..wake();
  }

  @override
  void didUpdateWidget(Core old) {
    super.didUpdateWidget(old);
    if (old.active != widget.active) fx.wake();
  }

  @override
  void dispose() {
    fx..cores.remove(this)..wake();
    super.dispose();
  }

  ModalRoute? route;
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    route = ModalRoute.of(context);
    fx.wake();
  }

  Rect? where() {
    final box = mounted ? context.findRenderObject() as RenderBox? : null;
    return box == null || !box.attached || !box.hasSize ? null : box.localToGlobal(Offset.zero) & box.size;
  }

  bool shows(Size screen) {
    if (!widget.active || !(route?.isCurrent ?? true)) return false;
    final w = where();
    return w != null && w.center.dy > 40 && w.center.dy < screen.height - 60;
  }

  @override
  Widget build(BuildContext context) => ExcludeSemantics(child: SizedBox.square(dimension: widget.size));
}

class _Field extends CustomPainter {
  _Field(this.skin) : super(repaint: fx);
  final Skin skin;

  /// A dot with its soft halo, drawn once and stamped: all of them go to the graphics chip together.
  static final ui.Image _dot = () {
    final r = ui.PictureRecorder(), c = Canvas(r);
    for (final (w, a) in const [(30.0, .05), (20.0, .1), (13.0, .22), (8.0, 1.0)]) {
      c.drawCircle(const Offset(32, 32), w, Paint()..color = Colors.white.withValues(alpha: a));
    }
    return r.endRecording().toImageSync(64, 64);
  }();
  static final _at = Float32List(150 * 4), _from = Float32List(150 * 4), _tint = Int32List(150);

  @override
  void paint(Canvas c, Size size) {
    final mix = skin.dark ? BlendMode.plus : BlendMode.srcOver, lit = fx.asking ? skin.orange : null;
    if (fx.r > 45) {  // the globe's lines, in four strengths instead of one call each
      final lines = List.generate(4, (_) => <Offset>[]);
      for (final (a, b) in fx.links) {
        final f = min(a.f, b.f), strong = (f - .6) * (.9 + (a.z + b.z) * .6);
        if (f >= .6 && strong > .04) lines[min((strong * 4.6).floor(), 3)]..add(Offset(a.px, a.py))..add(Offset(b.px, b.py));
      }
      for (final (i, l) in lines.indexed) {
        if (l.isNotEmpty) c.drawPoints(ui.PointMode.lines, l, Paint()..blendMode = mix..strokeWidth = .7..color = (lit ?? skin.p2).withValues(alpha: (i + .5) / 4.6));
      }
    }
    final near = fx.r < 45 ? .62 : 1.0;
    for (final (i, d) in fx.dots.indexed) {
      final front = .5 + d.z * .5, alpha = (.34 * (1 - d.f) + (.25 + .75 * front) * d.f).clamp(0.0, 1.0);
      final scale = d.size * (1 + d.f * (.45 * front + .1) * near) / 8, n = i * 4;
      _at[n] = scale;  // (no turning) then where its corner goes
      _at[n + 1] = 0;
      _at[n + 2] = d.px - 32 * scale;
      _at[n + 3] = d.py - 32 * scale;
      _from[n] = _from[n + 1] = 0;
      _from[n + 2] = _from[n + 3] = 64;
      _tint[i] = (d.f > .4 && lit != null ? lit : d.alt ? skin.p1 : skin.p2).withValues(alpha: alpha).toARGB32();
    }
    c.drawRawAtlas(_dot, _at, _from, _tint, BlendMode.modulate, null, Paint()..blendMode = mix..filterQuality = FilterQuality.low);
  }

  @override
  bool shouldRepaint(_Field old) => old.skin != skin;
}

/// The comet round the screen's edge while LuckyLook works; amber while it waits for Allow or Deny.
class _Comet extends CustomPainter {
  _Comet(this.skin, this.corner) : super(repaint: fx);
  final Skin skin;
  final double corner;

  @override
  void paint(Canvas c, Size size) {
    if (fx.glow < .01) return;
    final head = fx.asking ? skin.orange : skin.accent, all = Offset.zero & size;
    final ink = Paint()
      ..style = PaintingStyle.stroke
      ..shader = SweepGradient(
        colors: [Colors.transparent, Colors.transparent, skin.deep.withValues(alpha: fx.glow), head.withValues(alpha: fx.glow), (skin.dark ? Colors.white : head).withValues(alpha: fx.glow), Colors.transparent],
        stops: const [0, .52, .74, .94, .99, 1],
        transform: GradientRotation(fx.comet * 2 * pi),
      ).createShader(all);
    final edge = RRect.fromRectAndRadius(all.deflate(1.5), Radius.circular(corner));
    for (final (w, a) in const [(22.0, 0x12), (14.0, 0x1c), (8.0, 0x30), (2.5, 0xff)]) {  // the glow, without a blur
      c.drawRRect(edge, ink..strokeWidth = w..color = Color(a << 24 | 0xffffff));
    }
  }

  @override
  bool shouldRepaint(_Comet old) => old.skin != skin;
}

/// The three soft glows, painted once into a tiny picture that's stretched over the screen: they never change, and three
/// screen-sized gradients would otherwise be worked out again for every frame.
class _Glows extends CustomPainter {
  const _Glows(this.skin);
  final Skin skin;
  static final _kept = <Skin, ui.Image>{};

  ui.Image get picture => _kept[skin] ??= () {
        const w = 108.0, h = 234.0;
        final r = ui.PictureRecorder(), c = Canvas(r)..drawRect(const Rect.fromLTWH(0, 0, w, h), Paint()..color = skin.base);
        for (final (i, (x, y, size)) in const [(.05, .08, .95), (1.02, .34, .85), (.2, 1.0, 1.0)].indexed) {
          final p = Offset(x * w, y * h);
          c.drawCircle(p, size * w, Paint()..shader = ui.Gradient.radial(p, size * w, [skin.glows[i], skin.glows[i].withValues(alpha: 0)]));
        }
        return r.endRecording().toImageSync(w.toInt(), h.toInt());
      }();

  @override
  void paint(Canvas c, Size s) => c.drawImageRect(picture, const Rect.fromLTWH(0, 0, 108, 234), Offset.zero & s, Paint()..filterQuality = FilterQuality.medium..blendMode = BlendMode.src);

  @override
  bool shouldRepaint(_Glows old) => old.skin != skin;
}

/// The background of the whole app, under every page.
class Scene extends StatefulWidget {
  const Scene({super.key, required this.child});
  final Widget child;
  @override
  State<Scene> createState() => _SceneState();
}

class _SceneState extends State<Scene> with WidgetsBindingObserver {
  Timer? clock;
  int every = 0;
  final time = Stopwatch()..start();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    fx.onWake = start;
    start();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    fx.onWake = null;
    clock?.cancel();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState s) {
    if (s == AppLifecycleState.resumed) {
      fx.wake();
    } else if (s != AppLifecycleState.inactive) {  // out of sight: nothing runs
      clock?.cancel();
      clock = null;
    }
  }

  @override
  void didChangeMetrics() => fx.wake();

  /// 60 times a second for a moment while they gather or fly off, 30 otherwise, as on the PC; not at all at rest.
  void start([int? gap]) {
    if (clock != null && gap == null) return;
    clock?.cancel();
    every = gap ?? 33;
    clock = Timer.periodic(Duration(milliseconds: every), (_) => tick());
  }

  void tick() {
    if (!mounted) return;
    final s = min(time.elapsedMicroseconds / 1e6, .05);
    time.reset();
    if (fx.resting || fx.still && fx.idle >= 1) {
      clock?.cancel();
      clock = null;
      return;
    }
    fx.step(fx.still ? 5 : max(s, every / 1000), View.of(context).physicalSize / View.of(context).devicePixelRatio);  // (still: straight to where they belong)
    final want = fx.change < 1.4 && !fx.still ? 16 : 33;
    if (want != every) start(want);
  }

  @override
  Widget build(BuildContext context) {
    final skin = Skin.of(context);
    fx.still = MediaQuery.disableAnimationsOf(context);
    WidgetsBinding.instance.addPostFrameCallback((_) => fx.wake());
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: (skin.dark ? SystemUiOverlayStyle.light : SystemUiOverlayStyle.dark).copyWith(statusBarColor: Colors.transparent, systemNavigationBarColor: Colors.transparent, systemNavigationBarContrastEnforced: false),
      child: Listener(
        behavior: HitTestBehavior.translucent,
        onPointerDown: (_) => fx.wake(),
        child: Stack(fit: StackFit.expand, children: [
          RepaintBoundary(child: CustomPaint(painter: _Glows(skin))),
          RepaintBoundary(child: CustomPaint(painter: _Field(skin))),
          widget.child,
          IgnorePointer(child: RepaintBoundary(child: CustomPaint(painter: _Comet(skin, MediaQuery.viewPaddingOf(context).top > 24 ? 40 : 14)))),
        ]),
      ),
    );
  }
}

// ---------- pieces ----------

/// A pane of glass. solid: for what floats over other things, so they don't show through.
class Glass extends StatelessWidget {
  const Glass({super.key, required this.child, this.pad = const EdgeInsets.all(18), this.radius = 22, this.solid = false, this.colour, this.edge});
  final Widget child;
  final EdgeInsets pad;
  final double radius;
  final bool solid;
  final Color? colour, edge;

  @override
  Widget build(BuildContext context) {
    final s = Skin.of(context), round = BorderRadius.circular(radius);
    return DecoratedBox(
      decoration: BoxDecoration(
        borderRadius: round,
        color: colour ?? (solid ? s.menu : s.panel),
        border: Border.all(color: edge ?? s.edge),
        gradient: colour != null || solid ? null : LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [Color.alphaBlend(s.layer, s.panel), s.panel]),
      ),
      child: Padding(padding: pad, child: child),
    );
  }
}

/// Gives a little under the finger.
class Press extends StatefulWidget {
  const Press({super.key, required this.onTap, required this.child, this.label});
  final VoidCallback? onTap;
  final Widget child;
  final String? label;
  @override
  State<Press> createState() => _PressState();
}

class _PressState extends State<Press> {
  bool down = false;
  void set(bool d) { if (mounted && down != d) setState(() => down = d); }

  @override
  Widget build(BuildContext context) => Semantics(
        button: true, enabled: widget.onTap != null, label: widget.label,
        child: GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTapDown: widget.onTap == null ? null : (_) => set(true),
          onTapUp: (_) => set(false),
          onTapCancel: () => set(false),
          onTap: widget.onTap == null ? null : () { HapticFeedback.selectionClick(); widget.onTap!(); },
          child: AnimatedScale(scale: down ? .96 : 1, duration: const Duration(milliseconds: 160), curve: soft, child: AnimatedOpacity(opacity: widget.onTap == null ? .45 : 1, duration: const Duration(milliseconds: 160), child: widget.child)),
        ),
      );
}

class Btn extends StatelessWidget {
  const Btn(this.text, {super.key, required this.onTap, this.icon, this.primary = false, this.colour});
  final String text;
  final VoidCallback? onTap;
  final IconData? icon;
  final bool primary;
  final Color? colour;  // instead of the accent

  @override
  Widget build(BuildContext context) {
    final s = Skin.of(context), main = colour ?? s.accent, ink = primary ? (colour != null && s.dark ? const Color(0xff1d1203) : s.onAccent) : colour ?? s.fg;
    return Press(
      onTap: onTap,
      child: Container(
        constraints: const BoxConstraints(minHeight: 50),
        padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 12),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(16),
          color: primary ? null : s.layer,
          gradient: primary ? LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [main, colour ?? Color.lerp(s.accent, s.deep, .75)!]) : null,
          border: Border.all(color: primary ? Colors.white.withValues(alpha: .18) : s.edgeHi),
          boxShadow: primary && onTap != null ? [BoxShadow(color: main.withValues(alpha: .32), blurRadius: 26, offset: const Offset(0, 8))] : null,
        ),
        child: Row(mainAxisAlignment: MainAxisAlignment.center, mainAxisSize: MainAxisSize.min, children: [
          if (icon != null) ...[Icon(icon, size: 20, color: ink), const SizedBox(width: 10)],
          Flexible(child: Text(text, textAlign: TextAlign.center, style: TextStyle(color: ink, fontWeight: FontWeight.w600, fontSize: 15))),
        ]),
      ),
    );
  }
}

class RoundBtn extends StatelessWidget {
  const RoundBtn(this.icon, this.label, {super.key, required this.onTap, this.primary = false});
  final IconData icon;
  final String label;
  final VoidCallback? onTap;
  final bool primary;
  @override
  Widget build(BuildContext context) {
    final s = Skin.of(context);
    return Tooltip(
      message: label,
      child: Press(
        onTap: onTap, label: label,
        child: SizedBox.square(  // (48: comfortable to hit; what's drawn is smaller)
          dimension: 48,
          child: Center(
            child: AnimatedContainer(
              duration: const Duration(milliseconds: 220), width: 40, height: 40,
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(14),
                color: primary ? null : s.layer,
                gradient: primary ? LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [s.accent, Color.lerp(s.accent, s.deep, .75)!]) : null,
                border: Border.all(color: primary ? Colors.transparent : s.edge),
              ),
              child: Icon(icon, size: 20, color: primary ? s.onAccent : s.dim),
            ),
          ),
        ),
      ),
    );
  }
}

/// The PC's rings: glides to its value, with a soft glow under the arc.
class Ring extends StatelessWidget {
  const Ring({super.key, required this.part, required this.size, required this.child, this.width = 7, this.colour});
  final double part, size, width;
  final Widget child;
  final Color? colour;
  @override
  Widget build(BuildContext context) {
    final s = Skin.of(context);
    return SizedBox.square(
      dimension: size,
      child: TweenAnimationBuilder<double>(
        tween: Tween(begin: 0, end: part.clamp(0, 1).toDouble()),
        duration: MediaQuery.disableAnimationsOf(context) ? Duration.zero : const Duration(milliseconds: 1100),
        curve: soft,
        builder: (_, v, inside) => CustomPaint(painter: _RingInk(v, width, s, colour), child: Center(child: inside)),
        child: child,
      ),
    );
  }
}

class _RingInk extends CustomPainter {
  _RingInk(this.v, this.width, this.s, this.colour);
  final double v, width;
  final Skin s;
  final Color? colour;
  @override
  void paint(Canvas c, Size size) {
    final box = (Offset.zero & size).deflate(width / 2 + 3), ink = Paint()..style = PaintingStyle.stroke..strokeWidth = width..strokeCap = StrokeCap.round;
    c.drawArc(box, 0, 2 * pi, false, ink..color = s.edge);
    if (v <= 0) return;
    final from = colour ?? s.deep, to = colour ?? s.accent;
    ink.shader = SweepGradient(colors: [to, from, to], stops: [0, .02, v.clamp(.03, 1)], transform: const GradientRotation(-pi / 2)).createShader(box);
    for (final (more, a) in [(width, 0x16), (width * .5, 0x26), (0.0, 0xff)]) {  // the glow, without a blur
      c.drawArc(box, -pi / 2, 2 * pi * v, false, ink..strokeWidth = width + more..color = Color(a << 24 | 0xffffff));
    }
  }

  @override
  bool shouldRepaint(_RingInk o) => o.v != v || o.s != s || o.colour != colour;
}

/// Rises into place, a little after the one before it.
class Rise extends StatelessWidget {
  const Rise({super.key, required this.child, this.n = 0});
  final Widget child;
  final int n;
  @override
  Widget build(BuildContext context) => MediaQuery.disableAnimationsOf(context)
      ? child
      : TweenAnimationBuilder<double>(
          tween: Tween(begin: 0, end: 1),
          duration: Duration(milliseconds: 420 + 70 * n),
          curve: Interval(70 * n / (420 + 70 * n), 1, curve: soft),
          builder: (_, v, c) => Opacity(opacity: v, child: Transform.translate(offset: Offset(0, 14 * (1 - v)), child: c)),
          child: child,
        );
}

/// The logo; by day on its dark tile, as the app's icon has it (half of it is white).
class Logo extends StatelessWidget {
  const Logo(this.size, {super.key});
  final double size;
  @override
  Widget build(BuildContext context) {
    final tile = !Skin.of(context).dark;
    return Container(
      width: size, height: size, padding: EdgeInsets.all(tile ? size * .17 : 0),
      decoration: tile ? BoxDecoration(borderRadius: BorderRadius.circular(size * .28), gradient: const LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [Color(0xff1b2333), Color(0xff07090f)])) : null,
      child: Image.asset('assets/logo.png', cacheWidth: 256, excludeFromSemantics: true),
    );
  }
}

/// A small turning arc, on the particles' clock (an indicator of its own would make the phone draw at full speed).
class Spin extends StatelessWidget {
  const Spin(this.colour, {super.key});
  final Color colour;
  @override
  Widget build(BuildContext context) => CustomPaint(painter: _SpinInk(colour, Skin.of(context).edgeHi), child: const SizedBox.expand());
}

class _SpinInk extends CustomPainter {
  _SpinInk(this.colour, this.back) : super(repaint: fx);
  final Color colour, back;
  @override
  void paint(Canvas c, Size size) {
    final box = (Offset.zero & size).deflate(1), ink = Paint()..style = PaintingStyle.stroke..strokeWidth = 2..strokeCap = StrokeCap.round;
    c.drawArc(box, 0, 2 * pi, false, ink..color = back);
    c.drawArc(box, fx.comet * 9 * pi, pi * .6, false, ink..color = colour);
  }

  @override
  bool shouldRepaint(_SpinInk o) => o.colour != colour || o.back != back;
}

/// A small dot that says how it is.
class Lamp extends StatelessWidget {
  const Lamp(this.colour, {super.key});
  final Color colour;
  @override
  Widget build(BuildContext context) => Container(width: 8, height: 8, decoration: BoxDecoration(shape: BoxShape.circle, color: colour, boxShadow: [BoxShadow(color: colour.withValues(alpha: .7), blurRadius: 8)]));
}

/// The pages, in a floating pane.
class Dock extends StatelessWidget {
  const Dock({super.key, required this.at, required this.onGo});
  final int at;
  final void Function(int) onGo;
  static const pages = [(Icons.auto_awesome_outlined, 'Chat'), (Icons.account_balance_wallet_outlined, 'Money'), (Icons.smartphone_outlined, 'This phone'), (Icons.laptop_windows_outlined, 'My PC')];

  @override
  Widget build(BuildContext context) {
    final s = Skin.of(context);
    return Glass(
      solid: true, radius: 26, pad: const EdgeInsets.all(5),
      child: SizedBox(
        height: 54,
        child: LayoutBuilder(builder: (_, box) {
          final w = box.maxWidth / pages.length;
          return Stack(children: [
            AnimatedPositioned(
              duration: const Duration(milliseconds: 380), curve: soft, left: w * at, width: w, top: 0, bottom: 0,
              child: DecoratedBox(decoration: BoxDecoration(borderRadius: BorderRadius.circular(21), color: s.tint, border: Border.all(color: s.accent.withValues(alpha: .35)))),
            ),
            Row(children: [
              for (final (i, (icon, name)) in pages.indexed)
                Expanded(
                  child: Semantics(
                    selected: i == at,
                    child: Press(
                      onTap: () => onGo(i),
                      child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
                        Icon(icon, size: 21, color: i == at ? s.accent : s.dim),
                        const SizedBox(height: 3),
                        Text(name, maxLines: 1, textScaler: MediaQuery.textScalerOf(context).clamp(maxScaleFactor: 1.2), style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600, color: i == at ? s.accent : s.dim)),
                      ]),
                    ),
                  ),
                ),
            ]),
          ]);
        }),
      ),
    );
  }
}

InputDecoration box(BuildContext c, String label, String hint) {
  final s = Skin.of(c);
  OutlineInputBorder line(Color k) => OutlineInputBorder(borderRadius: BorderRadius.circular(16), borderSide: BorderSide(color: k));
  return InputDecoration(labelText: label, hintText: hint, labelStyle: TextStyle(color: s.dim), hintStyle: TextStyle(color: s.faint), filled: true, fillColor: s.layer, enabledBorder: line(s.edge), focusedBorder: line(s.accent));
}
