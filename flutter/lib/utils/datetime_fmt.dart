/// Date/time formatting — no intl dependency (ISO strings from API).
/// '2026-12-15T10:30:00+00:00' -> '15 Dec 2026,10:30' / '15 Dec 2026'
const _months = <String>[
  'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
];

/// Compact date+time: '15 Dec2026,10:30'. Unparseable -> original.
String shortDateTime(String? iso) {
  if (iso == null || iso.isEmpty) return '—';
  final s = iso.replaceAll('T', ' ');
  if (s.length < 16) return iso;
  final y = s.substring(0, 4);
  final mo = int.tryParse(s.substring(5, 7)) ?? 0;
  final d = s.substring(8, 10);
  final hm = s.substring(11, 16);
  if (mo < 1 || mo > 12) return iso;
  return '$d ${_months[mo - 1]} $y, $hm';
}

/// Date only: '15 Dec2026'. Unparseable -> original.
String shortDate(String? iso) {
  if (iso == null || iso.isEmpty) return '—';
  final s = iso.replaceAll('T', ' ');
  if (s.length < 10) return iso;
  final y = s.substring(0, 4);
  final mo = int.tryParse(s.substring(5, 7)) ?? 0;
  final d = s.substring(8, 10);
  if (mo < 1 || mo > 12) return iso;
  return '$d ${_months[mo - 1]} $y';
}
