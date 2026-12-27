import 'package:flutter/material.dart';

/// Renders the sanitized, admin-authored subset of HTML used for nurse terms.
/// Supported formatting: headings, paragraphs, emphasis, lists, font sizes,
/// and the alignment classes emitted by the admin terms editor.
class NurseTermsContent extends StatelessWidget {
  const NurseTermsContent({super.key, required this.html});

  final String html;

  static final _tokenPattern =
      RegExp(r'<(/?)([a-zA-Z0-9]+)([^>]*)>|([^<]+)', dotAll: true);
  static final _classPattern =
      RegExp(r'''class\s*=\s*["']([^"']*)["']''', caseSensitive: false);
  static final _sizePattern =
      RegExp(r'''size\s*=\s*["']?([1-7])["']?''', caseSensitive: false);

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context).textTheme;
    final bodyStyle = theme.bodyLarge ?? const TextStyle(fontSize: 16);
    final blocks = _parse(bodyStyle);
    if (blocks.isEmpty) {
      return Text('No nurse consent terms have been published.', style: bodyStyle);
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: blocks,
    );
  }

  List<Widget> _parse(TextStyle bodyStyle) {
    final output = <Widget>[];
    var spans = <InlineSpan>[];
    var blockStyle = bodyStyle;
    var inlineStyle = bodyStyle;
    var blockAlign = TextAlign.left;
    final inlineStack = <({String tag, TextStyle style})>[];
    final listStack = <({String tag, int count})>[];

    void flush() {
      if (spans.isNotEmpty) {
        output.add(
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: SelectableText.rich(
              TextSpan(style: blockStyle, children: spans),
              textAlign: blockAlign,
            ),
          ),
        );
      }
      spans = <InlineSpan>[];
      blockStyle = bodyStyle;
      inlineStyle = bodyStyle;
      blockAlign = TextAlign.left;
      inlineStack.clear();
    }

    for (final match in _tokenPattern.allMatches(html)) {
      final text = match.group(4);
      if (text != null) {
        final decoded = _decodeEntities(text);
        if (decoded.isNotEmpty) {
          spans.add(TextSpan(text: decoded, style: inlineStyle));
        }
        continue;
      }

      final closing = match.group(1) == '/';
      final tag = (match.group(2) ?? '').toLowerCase();
      final attributes = match.group(3) ?? '';
      final classes = _classPattern.firstMatch(attributes)?.group(1) ?? '';

      if (!closing) {
        if (tag == 'br') {
          spans.add(const TextSpan(text: '\n'));
        } else if (tag == 'hr') {
          flush();
          output.add(const Divider(height: 20));
        } else if (tag == 'ul' || tag == 'ol') {
          listStack.add((tag: tag, count: 0));
        } else if (tag == 'li') {
          if (spans.isNotEmpty) flush();
          final list = listStack.isEmpty ? null : listStack.last;
          if (list != null && list.tag == 'ol') {
            final updated = (tag: list.tag, count: list.count + 1);
            listStack[listStack.length - 1] = updated;
            spans.add(TextSpan(text: '${updated.count}.  ', style: inlineStyle));
          } else {
            spans.add(TextSpan(text: '•  ', style: inlineStyle));
          }
        } else if (_isBlock(tag)) {
          if (spans.isNotEmpty) flush();
          blockStyle = _blockTextStyle(tag, bodyStyle);
          inlineStyle = blockStyle;
          blockAlign = _alignment(classes);
        } else {
          final nextStyle = _inlineTextStyle(tag, attributes, classes, inlineStyle);
          if (nextStyle != inlineStyle) {
            inlineStack.add((tag: tag, style: nextStyle));
            inlineStyle = nextStyle;
          }
        }
      } else {
        if (tag == 'li' || _isBlock(tag)) {
          flush();
        } else if (tag == 'ul' || tag == 'ol') {
          if (spans.isNotEmpty) flush();
          if (listStack.isNotEmpty) listStack.removeLast();
        } else {
          for (var i = inlineStack.length - 1; i >= 0; i--) {
            if (inlineStack[i].tag == tag) {
              inlineStack.removeRange(i, inlineStack.length);
              inlineStyle = inlineStack.isEmpty
                  ? blockStyle
                  : inlineStack.last.style;
              break;
            }
          }
        }
      }
    }
    if (spans.isNotEmpty) flush();
    return output;
  }

  bool _isBlock(String tag) =>
      tag == 'p' ||
      tag == 'div' ||
      tag == 'blockquote' ||
      tag == 'h1' ||
      tag == 'h2' ||
      tag == 'h3' ||
      tag == 'h4' ||
      tag == 'h5';

  TextStyle _blockTextStyle(String tag, TextStyle base) {
    final size = switch (tag) {
      'h1' => 28.0,
      'h2' => 24.0,
      'h3' => 20.0,
      'h4' => 18.0,
      'h5' => 16.0,
      _ => base.fontSize,
    };
    return base.copyWith(
      fontSize: size,
      fontWeight: tag.startsWith('h') ? FontWeight.w700 : base.fontWeight,
      fontStyle: tag == 'blockquote' ? FontStyle.italic : base.fontStyle,
    );
  }

  TextAlign _alignment(String classes) {
    if (classes.contains('align-center')) return TextAlign.center;
    if (classes.contains('align-right')) return TextAlign.right;
    if (classes.contains('align-justify')) return TextAlign.justify;
    return TextAlign.left;
  }

  TextStyle _inlineTextStyle(
    String tag,
    String attributes,
    String classes,
    TextStyle current,
  ) {
    var style = current;
    if (tag == 'b' || tag == 'strong') {
      style = style.copyWith(fontWeight: FontWeight.w700);
    } else if (tag == 'i' || tag == 'em') {
      style = style.copyWith(fontStyle: FontStyle.italic);
    } else if (tag == 'u') {
      style = style.copyWith(decoration: TextDecoration.underline);
    } else if (tag == 's' || tag == 'strike') {
      style = style.copyWith(decoration: TextDecoration.lineThrough);
    } else if (tag == 'small') {
      style = style.copyWith(fontSize: (style.fontSize ?? 16) * .82);
    } else if (tag == 'font') {
      final sizeValue = int.tryParse(_sizePattern.firstMatch(attributes)?.group(1) ?? '');
      final size = switch (sizeValue) {
        1 => 10.0,
        2 => 12.0,
        3 => 14.0,
        4 => 18.0,
        5 => 22.0,
        6 => 28.0,
        7 => 34.0,
        _ => null,
      };
      if (size != null) style = style.copyWith(fontSize: size);
    }
    if (classes.contains('font-small')) {
      style = style.copyWith(fontSize: (style.fontSize ?? 16) * .82);
    } else if (classes.contains('font-large')) {
      style = style.copyWith(fontSize: (style.fontSize ?? 16) * 1.25);
    }
    return style;
  }

  String _decodeEntities(String value) => value.replaceAllMapped(
        RegExp(r'&(#x[0-9a-fA-F]+|#\d+|[a-zA-Z]+);'),
        (match) {
          final entity = match.group(1)!;
          const named = {
            'amp': '&',
            'lt': '<',
            'gt': '>',
            'quot': '"',
            'apos': "'",
            'nbsp': '\u00a0',
          };
          if (named.containsKey(entity)) return named[entity]!;
          try {
            final codePoint = entity.startsWith('#x')
                ? int.parse(entity.substring(2), radix: 16)
                : entity.startsWith('#')
                    ? int.parse(entity.substring(1))
                    : -1;
            if (codePoint >= 0 && codePoint <= 0x10ffff) {
              return String.fromCharCode(codePoint);
            }
          } catch (_) {
            // Preserve unknown or malformed HTML entities as written.
          }
          return match.group(0)!;
        },
      );
}
