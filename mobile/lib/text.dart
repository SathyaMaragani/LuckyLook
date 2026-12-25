import 'package:flutter/material.dart';

import 'look.dart';

/// LuckyLook's answers: the bits of Markdown the model writes (headings, lists, bold, code, tables).
class Answer extends StatelessWidget {
  const Answer(this.text, {super.key});
  final String text;

  static final _marks = RegExp(r'\*\*(.+?)\*\*|`([^`\n]+)`|\[([^\]\n]+)\]\((https?://[^)\s]+)\)');

  static List<InlineSpan> spans(String s) {
    final out = <InlineSpan>[];
    var at = 0;
    for (final m in _marks.allMatches(s)) {
      out.add(TextSpan(text: s.substring(at, m.start)));
      out.add(m[1] != null
          ? TextSpan(text: m[1], style: const TextStyle(fontWeight: FontWeight.w700))
          : m[2] != null
              ? TextSpan(text: m[2], style: const TextStyle(fontFamily: 'monospace'))
              : TextSpan(text: '${m[3]} (${m[4]})'));
      at = m.end;
    }
    return out..add(TextSpan(text: s.substring(at)));
  }

  @override
  Widget build(BuildContext context) {
    final s = Skin.of(context), body = TextStyle(fontSize: 15, height: 1.5, color: s.fg);
    final parts = <Widget>[], fixed = <String>[], rows = <List<String>>[];
    var code = false;
    void flush() {
      if (rows.isNotEmpty) {
        final wide = rows.map((r) => r.length).reduce((a, b) => a > b ? a : b);
        parts.add(Container(
          margin: const EdgeInsets.symmetric(vertical: 8),
          clipBehavior: Clip.antiAlias,
          decoration: BoxDecoration(color: s.layer, border: Border.all(color: s.edge), borderRadius: BorderRadius.circular(14)),
          child: SingleChildScrollView(scrollDirection: Axis.horizontal, child: Table(
            defaultColumnWidth: const IntrinsicColumnWidth(),
            border: TableBorder(horizontalInside: BorderSide(color: s.edge)),
            children: [for (final (n, r) in rows.indexed) TableRow(children: [
              for (var i = 0; i < wide; i++) ConstrainedBox(constraints: const BoxConstraints(maxWidth: 240), child: Padding(padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 9),
                  child: Text.rich(TextSpan(children: spans(i < r.length ? r[i] : '')), style: body.copyWith(fontSize: 13.5, height: 1.35, color: n == 0 ? s.dim : null, fontWeight: n == 0 ? FontWeight.w600 : null)))),
            ])],
          )),
        ));
        rows.clear();
      }
      if (fixed.isEmpty) return;
      parts.add(Container(
        width: double.infinity,
        margin: const EdgeInsets.symmetric(vertical: 6),
        padding: const EdgeInsets.all(13),
        decoration: BoxDecoration(color: s.base.withValues(alpha: .5), border: Border.all(color: s.edge), borderRadius: BorderRadius.circular(14)),
        child: SingleChildScrollView(scrollDirection: Axis.horizontal, child: Text(fixed.join('\n'), style: const TextStyle(fontFamily: 'monospace', fontSize: 13))),
      ));
      fixed.clear();
    }

    for (final l in text.trim().split('\n')) {
      if (l.trimLeft().startsWith('```')) {
        if (code) flush();
        code = !code;
        continue;
      }
      if (code) {
        fixed.add(l);
        continue;
      }
      if (l.startsWith('|')) {
        if (RegExp(r'^\|[\s:|-]+$').hasMatch(l)) continue;  // the line under the heading
        rows.add(l.substring(1, l.trimRight().length - (l.trimRight().length > 1 && l.trimRight().endsWith('|') ? 1 : 0)).split('|').map((x) => x.trim()).toList());
        continue;
      }
      flush();
      final head = RegExp(r'^#{1,6}\s+(.*)').firstMatch(l), item = RegExp(r'^(\s*)([-*•]|\d+\.)\s+(.*)').firstMatch(l);
      if (l.trim().isEmpty) {
        parts.add(const SizedBox(height: 8));
      } else if (head != null) {
        parts.add(Padding(padding: const EdgeInsets.only(top: 6, bottom: 2), child: Text.rich(TextSpan(children: spans(head[1]!)), style: display(context, 17.5))));
      } else if (item != null) {
        parts.add(Padding(
          padding: EdgeInsets.only(left: 4 + item[1]!.length * 6.0, top: 2, bottom: 2),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [Text(item[2]!.length > 1 ? '${item[2]} ' : '•  ', style: body.copyWith(color: s.accent, fontWeight: FontWeight.w700)), Expanded(child: Text.rich(TextSpan(children: spans(item[3]!)), style: body))]),
        ));
      } else {
        parts.add(Text.rich(TextSpan(children: spans(l)), style: body));
      }
    }
    flush();
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: parts);
  }
}
