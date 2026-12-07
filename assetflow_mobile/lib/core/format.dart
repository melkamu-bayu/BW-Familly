import 'package:intl/intl.dart';

/// Formatting helpers shared by every screen (mirrors the admin web's format.ts).
class Fmt {
  Fmt._();

  static final _money = NumberFormat('#,##0.00', 'en_US');
  static final _num = NumberFormat('#,##0.###', 'en_US');
  static final _compact = NumberFormat.compact(locale: 'en_US');
  static final _date = DateFormat('d MMM yyyy');
  static final _dateTime = DateFormat('d MMM yyyy, HH:mm');
  static final _iso = DateFormat('yyyy-MM-dd');

  static String money(num? value, [String currency = 'ETB']) =>
      value == null ? '—' : '$currency ${_money.format(value)}';

  static String number(num? value) => value == null ? '—' : _num.format(value);

  static String compact(num value) => _compact.format(value);

  static String percent(num? value) => value == null ? '—' : '${value.toStringAsFixed(1)}%';

  static String date(String? iso) {
    if (iso == null || iso.isEmpty) return '—';
    final d = DateTime.tryParse(iso);
    return d == null ? iso : _date.format(d.toLocal());
  }

  static String dateTime(String? iso) {
    if (iso == null || iso.isEmpty) return '—';
    final d = DateTime.tryParse(iso);
    return d == null ? iso : _dateTime.format(d.toLocal());
  }

  static String isoDate(DateTime d) => _iso.format(d);

  static String today() => _iso.format(DateTime.now());

  static String humanize(String? value) {
    if (value == null || value.isEmpty) return '—';
    return value
        .replaceAll(RegExp(r'[_-]+'), ' ')
        .split(' ')
        .where((w) => w.isNotEmpty)
        .map((w) => w[0].toUpperCase() + w.substring(1))
        .join(' ');
  }
}

/// Lenient JSON number parsing: the API serialises Decimal as strings.
double toDouble(Object? v) {
  if (v == null) return 0;
  if (v is num) return v.toDouble();
  return double.tryParse(v.toString()) ?? 0;
}

double? toDoubleOrNull(Object? v) {
  if (v == null) return null;
  if (v is num) return v.toDouble();
  return double.tryParse(v.toString());
}
