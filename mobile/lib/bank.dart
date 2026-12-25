/// Turns bank messages into transactions, on the phone, by rules only. What it isn't sure of it doesn't guess: such a
/// message is counted as "couldn't read" and shown to the owner instead of becoming a wrong amount.
library;

class Txn {
  Txn({required this.id, required this.at, required this.amount, required this.out, required this.who, this.account = '', this.ref = '', this.card = false, this.kind = '', this.note = ''});
  final String id;  // sms:<number in the phone's message store>, or own:<when> for one typed in
  final DateTime at;
  final int amount;  // in paise: money is never a fraction that rounds
  final bool out;
  final String who, account, ref;
  final bool card;
  String kind;  // '' a normal payment, 'own' between the owner's own accounts (not counted), 'back' a refund
  String note;

  Map<String, dynamic> toJson() => {'id': id, 'at': at.millisecondsSinceEpoch, 'n': amount, 'out': out, 'who': who, if (account != '') 'acc': account, if (ref != '') 'ref': ref, if (card) 'card': true, if (kind != '') 'kind': kind, if (note != '') 'note': note};
  static Txn from(Map j) => Txn(
      id: j['id'], at: DateTime.fromMillisecondsSinceEpoch(j['at']), amount: j['n'], out: j['out'], who: j['who'], account: j['acc'] ?? '', ref: j['ref'] ?? '', card: j['card'] ?? false, kind: j['kind'] ?? '', note: j['note'] ?? '');
}

/// A bill or automatic payment a message says is coming.
class Coming {
  Coming(this.who, this.amount, this.day, this.at);
  final String who;
  final int amount;
  final DateTime? day;
  final DateTime at;
}

enum Not { money, code, coming, failed, unsure }

RegExp _r(String s) => RegExp(s, caseSensitive: false);

const _money = r'(?:rs\.?|inr|₹)\s*[:.]?\s*';
final _amount = _r('$_money(\\d[\\d,]*(?:\\.\\d{1,2})?)');
final _bare = _r(r'(?:debited|credited)\s+(?:by|for|with)\s+(\d[\d,]*(?:\.\d{1,2})?)(?![\d/-])');  // SBI leaves "Rs" out
final _balance = _r(r'(?:bal(?:ance)?|lmt|limit|outstanding|o/s)\b[^\d]{0,24}$');
final _code = _r(r'\b(?:otp|one[- ]time (?:password|pin)|verification code|passcode|cvv|upi pin)\b');
final _codeIs = _r(r'(?:otp|password|code|pin)\s*(?:is|for|to|:)|\bis\s+(?:your|the)?\s*(?:otp|one|sbi otp|verification|passcode)|^\D{0,12}\d{4,8}\s+is\b');
final _failed = _r(r'\b(?:declined|failed|unsuccessful|not (?:been )?(?:processed|successful|completed)|could not be|insufficient|rejected|dishonou?red)\b');
final _comingWords = _r(r'\b(?:(?:will|shall|to|would) be (?:auto[- ]?)?(?:debited|deducted|charged|paid|presented)|(?:is|are|payment|amt|amount|bill)\s+(?:is\s+)?due|due (?:on|date|by|dt)|min(?:imum)?\.? (?:amt|amount|amount payable)? ?due|total (?:amt|amount) due|upcoming (?:mandate|payment|debit)|requested (?:money|payment|rs|inr)|has requested|collect request)\b');
final _advert = _r(r'\b(?:pre-?approved|apply now|offer|get up ?to|win |earn |cashback up|eligible|click|t&c|loan of|convert (?:it )?(?:in)?to emi|limit (?:has been )?(?:increased|enhanced))\b');
final _out = _r(r'\b(?:debited|debit|sent|spent|paid|withdrawn|withdrawal|purchase(?:d)?|deducted|charged|used (?:for|at)|dr\.?)(?=\W|$)');
final _in = _r(r'\b(?:credited|received|deposited|refund(?:ed)?|reversed|reversal|cr\.?)(?=\W|$)');
final _account = _r(r'\b(?:a\s?/?\s?c(?:ct)?|acct|account|card|ac)\b\.?\s*(?:no\.?|number|ending(?: with| in)?)?\s*[:.-]?\s*[x*.\s]*(\d{3,6})\b');
final _refs = _r(r'\b(?:ref(?:erence)?|upi|rrn|utr|imps|neft|txn|refno|p2[am])[^\d\n]{0,14}(\d{9,18})\b');

int _paise(String s) {
  final p = s.replaceAll(',', '').split('.');
  return int.parse(p[0]) * 100 + (p.length > 1 && p[1].isNotEmpty ? int.parse(p[1].padRight(2, '0')) : 0);
}

/// The amount the message is about: the one next to the word that says what happened, never a balance or limit.
int? _amountOf(String t, int verb) {
  int? best;
  var near = 1 << 20;
  for (final m in _amount.allMatches(t)) {
    if (_balance.hasMatch(t.substring(m.start < 40 ? 0 : m.start - 40, m.start))) continue;
    final far = m.start > verb ? m.start - verb : verb - m.end;
    if (far < near) {
      near = far;
      best = _paise(m[1]!);
    }
  }
  if (best != null) return best;
  final m = _bare.firstMatch(t);
  return m == null ? null : _paise(m[1]!);
}

const _end = r'(?=\s+(?:on|ref|refno|upi|via|using|thru|dated|dt|at \d|avl|avbl|aval|not you|if not|info|is|has|rrn|utr|imps|neft|mandate|autopay|credited|debited|received|towards)\b|\s*[;,(\n]|\.(?:\s|$|upi|ref|not)|\s*$|\s+-\s?[A-Z])';
final _whoOut = [
  _r('upi/p2[am]/\\d+/([^/\\n]{2,40})'),
  _r('(?:trf|transfer(?:red)?|paid|sent|payment|cr\\.?|credited)\\s+to\\s+(?:vpa\\s+)?(.{2,45}?)$_end'),
  _r(r';\s*(.{2,40}?)\s+credited'),
  _r('\\bto\\s+(?:vpa\\s+)?(.{2,45}?)$_end'),
  _r('\\b(?:at|towards|for)\\s+(.{2,45}?)$_end'),
  _r('\\d{2,4}\\s+on\\s+([a-z].{1,45}?)$_end'),  // "… on 12-Dec-25 on AMAZON."
  _r(r'\bist\n+([^\n]{2,40})'),  // Axis cards: the shop on a line of its own
];
final _whoIn = [
  _r('upi/p2[am]/\\d+/([^/\\n]{2,40})'),
  _r('\\b(?:from|frm)\\s+(?:vpa\\s+)?(.{2,45}?)$_end'),
  _r('\\bby\\s+(?:vpa\\s+)?(?!rs|inr|₹|\\d)(.{2,45}?)$_end'),
  _r('\\binfo:?\\s*(.{2,45}?)$_end'),
];
final _notWho = _r(r'^(?:(?:your|ur|the|a/?c|acct?|account|card|you|block|report|call|dispute|rs|inr|any|this|is|an?|bank)\b|₹|\d{1,2}[-/ ]|upi$|vpa$|mob\w* bk|hdfc bank a)');

/// "swiggy.stores@axisbank" -> "Swiggy Stores"; a phone number stays mostly hidden.
String tidyName(String s) {
  var n = s.trim().replaceAll(RegExp(r'\s+'), ' ');
  final at = n.indexOf('@');
  if (at > 0) n = n.substring(0, at);
  final digits = n.replaceAll(RegExp(r'\D'), '');
  if (digits.length >= 10 && digits.length > n.length * .6) return 'UPI ••${digits.substring(digits.length - 4)}';
  if (at > 0) n = n.replaceAll(RegExp(r'[-._]?\d{4,}$|[-._](?:rzp|payu|bdsi|razorpay|paytm)\w*$', caseSensitive: false), '');
  n = n.replaceAll(RegExp(r'[._*]+'), ' ').replaceAll(RegExp(r'^[\W_]+|[\W_]+$'), '').replaceAll(RegExp(r'\s+'), ' ');
  final many = n.contains(' ');  // (short capitals alone stay: KFC, BSNL)
  return n.split(' ').map((w) => w.length > 3 || w.length > 1 && w == w.toLowerCase() || many && w.length > 1 && (w.contains(RegExp('[AEIOUY]')) || w == 'LTD' || w == 'PVT' || w == 'SRI') ? w[0].toUpperCase() + w.substring(1).toLowerCase() : w).join(' ');
}

String _who(String all, bool out) {
  final t = all.split(_r(r'\b(?:not you|not u|if not|never share|call \d|sms block|to block|fwd this)')).first;  // (what follows is the bank's helpline)
  for (final r in out ? _whoOut : _whoIn) {
    for (final m in r.allMatches(t)) {
      final n = m[1]!.trim();
      if (n.length < 2 || _notWho.hasMatch(n) || !n.contains(RegExp('[A-Za-z0-9]')) || RegExp(r'^[x*]+\d+$', caseSensitive: false).hasMatch(n)) continue;
      final got = tidyName(n);
      if (got.length > 1) return got;
    }
  }
  return '';
}

final _days = _r(r'\b(\d{1,2})[-/ ]?(\d{1,2}|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[-/ ,]*(\d{4}|\d{2})\b');
const _months = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
DateTime? dayIn(String t) {
  for (final m in _days.allMatches(t)) {
    final d = int.parse(m[1]!), mo = int.tryParse(m[2]!) ?? _months.indexOf(m[2]!.toLowerCase().substring(0, 3)) + 1, y = int.parse(m[3]!);
    if (d >= 1 && d <= 31 && mo >= 1 && mo <= 12) return DateTime(y < 100 ? 2000 + y : y, mo, d);
  }
  return null;
}

/// One message: a [Txn], a [Coming] payment, or why it's neither ([Not]).
Object readMessage(String id, String text, DateTime at) {
  final t = text.replaceAll('\r', '').trim();
  if (_code.hasMatch(t) && _codeIs.hasMatch(t)) return Not.code;
  final o = _out.firstMatch(t), i = _in.firstMatch(t);
  if (_failed.hasMatch(t)) return Not.failed;
  if (_comingWords.hasMatch(t)) {
    final m = _amount.firstMatch(t);
    if (m == null || _advert.hasMatch(t)) return Not.coming;
    return Coming(_who(t, true), _paise(m[1]!), dayIn(t), at);
  }
  if (o == null && i == null) return _amount.hasMatch(t) && !_advert.hasMatch(t) && _account.hasMatch(t) && !_code.hasMatch(t) ? Not.unsure : Not.money;
  if (_advert.hasMatch(t) && !_account.hasMatch(t)) return Not.money;
  // the first of the two words says it: "debited for Rs 250; SWIGGY credited", "Rs.250 Dr. from … and Cr. to …"
  final out = i == null || o != null && o.start < i.start, verb = (out ? o! : i).start;
  final amount = _amountOf(t, verb);
  if (amount == null || amount == 0) return _code.hasMatch(t) || !_account.hasMatch(t) ? Not.money : Not.unsure;
  final account = _account.firstMatch(t)?[1] ?? '', ref = _refs.firstMatch(t)?[1] ?? '', who = _who(t, out), low = t.toLowerCase();
  // no account, card or reference anywhere: not a bank speaking about the owner's money (a shop's "Rs 500 paid, thanks")
  if (account == '' && ref == '' && !_r(r'\b(?:upi|wallet|bank)\b').hasMatch(t)) return Not.money;
  final card = _r(r'\bcard\b').hasMatch(t) && !_r(r'\ba/?c\b').hasMatch(t), refund = !out && _r(r'\b(?:refund|revers)').hasMatch(t);
  final cardBill = !out && !refund && _r(r'payment[^.]{0,60}(?:received|credited)|(?:received|credited)[^.]{0,60}(?:towards|to) your[^.]{0,30}card').hasMatch(t) && low.contains('card');
  final cash = out && _r(r'\bwithdraw|\batm\b').hasMatch(t);
  return Txn(
    id: id, at: at, amount: amount, out: out, account: account.length > 4 ? account.substring(account.length - 4) : account, ref: ref, card: card,
    who: cash ? 'Cash withdrawal' : cardBill ? 'Card payment' : who, kind: cardBill ? 'own' : refund ? 'back' : '',
  );
}

/// The same payment told twice (the bank and the app, or two senders) counts once; money that left one of the owner's
/// accounts and arrived in another isn't spending.
List<Txn> settle(Iterable<Txn> all) {
  final out = <Txn>[];
  for (final t in [...all]..sort((a, b) => a.at.compareTo(b.at))) {
    var again = false;
    for (final e in out.reversed) {
      if (t.at.difference(e.at).inDays > 2) break;
      if (t.amount != e.amount || t.id.startsWith('own:') || e.id.startsWith('own:')) continue;
      final sameRef = t.ref != '' && t.ref == e.ref;
      if (t.out == e.out) {
        // without a number to go by: only within minutes, on the same account, and to the same name (or one unnamed)
        if (sameRef || (t.ref == '' || e.ref == '') && t.at.difference(e.at).inMinutes < 5 && t.account == e.account && (t.who == e.who || t.who == '' || e.who == '')) {
          again = true;
          break;
        }
      } else if (sameRef && t.account != e.account) {
        t.kind = e.kind = 'own';
      }
    }
    if (!again) out.add(t);
  }
  return out;
}

// ---------- what it was for ----------

const categories = ['Food', 'Groceries', 'Transport', 'Shopping', 'Bills', 'Fun', 'Health', 'Education', 'Cash', 'People', 'Other'];
final _kinds = {
  'Groceries': _r(r'bigbasket|blinkit|grofers|zepto|instamart|dmart|avenue super|more retail|jiomart|reliance (?:fresh|smart)|ratnadeep|spencer|grocer|kirana|supermar|milk|vegetable|provision'),
  'Food': _r(r'swiggy|zomato|eatclub|domino|pizza|kfc|mcdonald|burger|starbucks|cafe|coffee|restaurant|biryani|bakery|bakers|sweets|dhaba|tiffin|canteen|mess\b|hotel|foods?\b|juice|tea\b|chai|ice ?cream|kitchen'),
  'Transport': _r(r'uber|\bola\b|olacabs|rapido|irctc|railway|redbus|abhibus|apsrtc|tsrtc|metro|petrol|fuel|hpcl|bpcl|iocl|indian ?oil|filling|fastag|toll|parking|indigo|air ?india|makemytrip|goibibo|ixigo|cleartrip|yulu'),
  'Bills': _r(r'airtel|\bjio\b|jio (?:prepaid|fiber|recharge)|vodafone|\bvi\b|bsnl|recharge|electric|apspdcl|apepdcl|apcpdcl|tsspdcl|tgspdcl|bescom|tneb|power|broadband|act fibernet|\bgas\b|indane|hp ?gas|bharat ?gas|water|\brent\b|insurance|\blic\b|\bemi\b|loan|billdesk|tata ?play|\bdth\b'),
  'Fun': _r(r'netflix|spotify|hotstar|prime video|youtube|google play|playstore|bookmyshow|\bpvr\b|inox|cinema|steam|playstation|xbox|dream11|apple\.com|apple services|sonyliv|zee5|gaana'),
  'Health': _r(r'apollo|pharma|medplus|medical|hospital|clinic|\b1mg\b|netmeds|pharmeasy|diagnost|dental|doctor|\bgym\b|cult\.?fit|\blab\b'),
  'Education': _r(r'university|college|school|\bklu?\b|koneru|academy|institute|udemy|coursera|unacademy|byju|book ?(?:store|stall|depot)|stationer|xerox|exam|tuition|\bfees?\b'),
  'Shopping': _r(r'amazon|flipkart|myntra|ajio|meesho|nykaa|snapdeal|croma|reliance digital|decathlon|ikea|lifestyle|westside|trends|zudio|max fashion|\bmart\b|store|shop|fashion|textile|mobiles|electronics|enterprises|traders'),
};

String categoryOf(Txn t) {
  if (t.who == 'Cash withdrawal') return 'Cash';
  for (final k in _kinds.entries) {
    if (k.value.hasMatch(t.who)) return k.key;
  }
  if (t.who.startsWith('UPI ••')) return 'People';
  return 'Other';
}

/// Payments that come back: the same name and about the same amount, about a month (or a week) apart, three times.
List<({String who, int amount, DateTime next})> regular(List<Txn> all, DateTime now) {
  final by = <String, List<Txn>>{};
  for (final t in all) {
    if (t.out && t.kind == '' && t.who != '' && t.who != 'Cash withdrawal') (by[t.who.toLowerCase()] ??= []).add(t);
  }
  final got = <({String who, int amount, DateTime next})>[];
  for (final l in by.values) {
    if (l.length < 3) continue;
    l.sort((a, b) => a.at.compareTo(b.at));
    final last = l.sublist(l.length - 3), gaps = [for (var i = 1; i < 3; i++) last[i].at.difference(last[i - 1].at).inHours / 24];
    final alike = last.every((t) => (t.amount - last[2].amount).abs() <= last[2].amount * .15), day = last[2].at;
    if (alike && gaps.every((g) => g > 26 && g < 34)) {
      final next = DateTime(day.year, day.month + 1, day.day);
      if (next.isAfter(now.subtract(const Duration(days: 10)))) got.add((who: last[2].who, amount: last[2].amount, next: next));
    }
  }
  return got..sort((a, b) => a.next.compareTo(b.next));
}

/// "₹1,23,456.50", as it's written in India.
String rupees(int paise, {bool cents = true}) {
  final whole = '${paise.abs() ~/ 100}', part = paise.abs() % 100;
  var s = whole.length <= 3 ? whole : '${whole.substring(0, whole.length - 3).replaceAllMapped(RegExp(r'\B(?=(\d{2})+$)'), (_) => ',')},${whole.substring(whole.length - 3)}';
  if (cents && part > 0) s += '.${'$part'.padLeft(2, '0')}';
  return '${paise < 0 ? '−' : ''}₹$s';
}
