// The bank message reader, on made-up messages in the formats Indian banks use. Run in mobile/: flutter test
import 'package:flutter_test/flutter_test.dart';
import 'package:luckylook/bank.dart';

final day = DateTime(2025, 12, 12, 10, 20);
Object read(String s) => readMessage('sms:1', s, day);

/// what it should say: amount in rupees, out?, who, account
const good = <String, (double, bool, String, String)>{
  // HDFC
  'Sent Rs.250.00\nFrom HDFC Bank A/C *1234\nTo SWIGGY\nOn 12/12/25\nRef 512345678901\nNot You?\nCall 18002586161/SMS BLOCK UPI to 7308080808': (250, true, 'Swiggy', '1234'),
  'Spent Rs.1,499.50 On HDFC Bank Card 5678 At AMAZON PAY INDIA On 2025-12-12:10:20:30.Not You? To Block+Reissue Call 18002586161': (1499.5, true, 'Amazon Pay India', '5678'),
  'Credit Alert!\nRs.500.00 credited to HDFC Bank A/c XX1234 on 12-12-25 from VPA ravikumar@okaxis (UPI 512345678902)': (500, false, 'Ravikumar', '1234'),
  'Rs.2000 withdrawn from HDFC Bank Card x5678 at +BENZ CIRCLE ATM on 2025-12-12:10:20:30 Avl bal Rs.10,234.00 Not you? Call 18002586161': (2000, true, 'Cash withdrawal', '5678'),
  // SBI (no "Rs" at all in the first)
  'Dear UPI user A/C X1234 debited by 250.0 on date 12Dec25 trf to ZOMATO LTD Refno 512345678901. If not u? call 1800111109. -SBI': (250, true, 'Zomato Ltd', '1234'),
  'Dear SBI User, your A/c X1234-credited by Rs.12500 on 12Dec25 transfer from RAVI KUMAR Ref No 512345678903 -SBI': (12500, false, 'Ravi Kumar', '1234'),
  // ICICI: "credited" is about the shop here
  'ICICI Bank Acct XX123 debited for Rs 85.00 on 12-Dec-25; BLINKIT credited. UPI:512345678904. Call 18002662 for dispute. SMS BLOCK 123 to 9215676766.': (85, true, 'Blinkit', '123'),
  'INR 499.00 spent using ICICI Bank Card XX9012 on 12-Dec-25 on NETFLIX. Avl Limit: INR 1,00,000.00. If not you, call 1800 2662/SMS BLOCK 9012 to 9215676766.': (499, true, 'Netflix', '9012'),
  'Dear Customer, Acct XX123 is credited with Rs 1,20,000.00 on 12-Dec-25 from ACME PVT LTD. UPI:512345678905-ICICI Bank.': (120000, false, 'Acme Pvt Ltd', '123'),
  // Axis
  'INR 320.00 debited\nA/c no. XX4321\n12-12-25, 10:20:30\nUPI/P2M/512345678906/RAPIDO\nNot you? SMS BLOCKUPI Cust ID to 919951860002\nAxis Bank': (320, true, 'Rapido', '4321'),
  'Spent INR 899\nAxis Bank Card no. XX7788\n12-12-25 10:20:30 IST\nMYNTRA\nAvl Limit: INR 99101\nNot you? SMS BLOCK 7788 to 919951860002': (899, true, 'Myntra', '7788'),
  // Kotak, Union, Canara, Bank of Baroda, PNB, IDFC, Federal
  'Sent Rs.60.00 from Kotak Bank AC X4455 to chaipoint@ybl on 12-12-25.UPI Ref 512345678907. Not you, https://kotak.com/KBANKT/Fraud': (60, true, 'Chaipoint', '4455'),
  'Received Rs.700.00 in your Kotak Bank AC X4455 from 9876543210@ybl on 12-12-25.UPI Ref:512345678908.': (700, false, 'UPI ••3210', '4455'),
  'A/c *6677 Debited for Rs:150.00 on 12-12-2025 10:20:30 by Mob Bk ref no 512345678909 Avl Bal Rs:1234.50.If not you, Call 1800222243 -Union Bank of India': (150, true, '', '6677'),
  'An amount of INR 2,300.00 has been DEBITED to your account XXX8899 on 12/12/2025. Total Avail.bal INR 5,432.00.- Canara Bank': (2300, true, '', '8899'),
  'Rs.45.00 Dr. from A/C XXXXXX3344 and Cr. to metro.hyd@paytm. Ref:512345678910. AvlBal:Rs9876.50(2025:12:12 10:20:30). Not you? Call 18005700-BOB': (45, true, 'Metro Hyd', '3344'),
  'Ac XXXXXXXX2211 Debited with Rs.999.00, 12-12-2025 10:20:30 thru UPI:512345678911. Aval Bal 4321.00 CR. Not You? Fwd this SMS to 9264192641-PNB': (999, true, '', '2211'),
  'Your A/C XXXXXXX5566 is debited by INR 1,050.00 on 12/12/25 10:20. New Bal :INR 7,654.00. Not you? Call 180010888 - IDFC FIRST Bank': (1050, true, '', '5566'),
  'Rs 75.00 debited via UPI on 12-12-2025 10:20:30 to VPA kiranstores@okicici.Ref No 512345678912.Small txns?Use UPI Lite!-Federal Bank': (75, true, 'Kiranstores', ''),
  'Refund of Rs.349.00 from FLIPKART credited to your Card XX5678 on 12-12-25. -HDFC Bank': (349, false, 'Flipkart', '5678'),
  'Rs 100.00 debited from A/c XX1234 on 12-12-25 to KRISHNA STORES. Never share OTP or PIN with anyone. Ref 512345678913 -SBI': (100, true, 'Krishna Stores', '1234'),
};

void main() {
  test('reads payments', () {
    final wrong = <String>[];
    for (final MapEntry(key: text, value: (amount, out, who, account)) in good.entries) {
      final got = read(text), want = ((amount * 100).round(), out, who, account), is_ = got is Txn ? (got.amount, got.out, got.who, got.account) : got;
      if (is_ != want) wrong.add('$is_ instead of $want: ${text.replaceAll('\n', ' / ')}');
    }
    expect(wrong, isEmpty, reason: wrong.join('\n'));
    expect((read(good.keys.first) as Txn).ref, '512345678901');
    expect((read('Refund of Rs.349.00 from FLIPKART credited to your Card XX5678 on 12-12-25. -HDFC Bank') as Txn).kind, 'back');
  });

  test('never takes codes, adverts, failures, or what is still to come, for a payment', () {
    for (final (text, why) in [
      ('123456 is your OTP for txn of Rs.2,500.00 at AMAZON on HDFC Bank card 5678. Do not share it with anyone.', Not.code),
      ('OTP is 445566 for INR 999.00 debited from A/c XX1234. -SBI', Not.code),
      ('Dear Customer, your One Time Password is 889900 to pay Rs 100', Not.code),
      ('Your txn of Rs.500.00 on Card XX5678 at SWIGGY was declined due to insufficient funds.', Not.failed),
      ('UPI payment of Rs 250 from A/c XX1234 to RAVI failed. Any amount debited will be refunded.', Not.failed),
      ('Congratulations! Get a pre-approved loan of Rs.5,00,000. Apply now https://x.in', Not.money),
      ('Your order is out for delivery. Pay Rs 499 cash.', Not.money),
      ('Hi, dinner at 8?', Not.money),
      ('Rs 500 paid, thank you for shopping with us. Visit again!', Not.money),
      ('RAVI KUMAR has requested money from you on Google Pay. On approving, INR 900 will be debited from your A/c', null),
    ]) {
      final got = read(text);
      expect(got, isNot(isA<Txn>()), reason: text);
      if (why != null) expect(got, why, reason: text);
    }
    final due = read('HDFC Bank Credit Card XX5678 Statement: Total Amt due Rs.12,345.00, Min Amt due Rs.620.00 due date 05-01-2026');
    expect(due, isA<Coming>());
    expect(((due as Coming).amount, due.day), (1234500, DateTime(2026, 1, 5)));
    expect((read('Rs.149.00 will be debited on 15/12/2025 from HDFC Bank Card 5678 for SPOTIFY mandate') as Coming).who, 'Spotify');
    expect(read('Transaction alert for INR 40.00 on your account XX1234. -XYZ Bank'), Not.unsure, reason: 'in or out? it must not guess');
  });

  test('counts a payment once, and moving money between own accounts not at all', () {
    Txn t(String id, int rs, bool out, {String ref = '', String acc = '1234', String who = 'Swiggy', int min = 0}) => Txn(id: id, at: day.add(Duration(minutes: min)), amount: rs * 100, out: out, who: who, account: acc, ref: ref);
    expect(settle([t('a', 250, true, ref: '5123'), t('b', 250, true, ref: '5123', who: '')]).length, 1);
    expect(settle([t('a', 20, true, ref: '1'), t('b', 20, true, ref: '2')]).length, 2, reason: 'two teas are two teas');
    expect(settle([t('a', 20, true), t('b', 20, true, min: 60)]).length, 2);
    final own = settle([t('a', 5000, true, ref: '77', who: 'Me'), t('b', 5000, false, ref: '77', acc: '9999', who: 'Me')]);
    expect(own.map((x) => x.kind), ['own', 'own']);
    final bill = read('Payment of Rs 12,345.00 has been received towards your ICICI Bank Credit Card XX9012 on 12-Dec-25.') as Txn;
    expect(bill.kind, 'own');
  });

  test('categories, regular payments and rupees', () {
    String of(String who) => categoryOf(Txn(id: 'x', at: day, amount: 1, out: true, who: who));
    expect([of('Swiggy Instamart'), of('Zomato Ltd'), of('Rapido'), of('Netflix'), of('UPI ••3210'), of('Cash withdrawal'), of('K L University'), of('Qwerty')], ['Groceries', 'Food', 'Transport', 'Fun', 'People', 'Cash', 'Education', 'Other']);
    final n = [for (final m in [9, 10, 11, 12]) Txn(id: '$m', at: DateTime(2025, m, 5), amount: 64900, out: true, who: 'Netflix'), for (var i = 0; i < 5; i++) Txn(id: 's$i', at: DateTime(2025, 12, i + 1), amount: 20000, out: true, who: 'Swiggy')];
    expect(regular(n, day).map((r) => (r.who, r.next)), [('Netflix', DateTime(2026, 1, 5))]);
    expect(regular(n, DateTime(2026, 6)), isEmpty, reason: 'it stopped');
    expect([rupees(12345650), rupees(50000), rupees(5), rupees(100000000, cents: false), rupees(-2000)], ['₹1,23,456.50', '₹500', '₹0.05', '₹10,00,000', '−₹20']);
  });
}
