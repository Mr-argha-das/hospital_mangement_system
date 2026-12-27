import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:wecare_newapp/features/nurse/widgets/nurse_terms_content.dart';

void main() {
  testWidgets('renders admin-authored headings, emphasis and font sizes',
      (tester) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: NurseTermsContent(
            html: '<h2 class="align-center">Nurse terms</h2>'
                '<p>Read <strong>carefully</strong> '
                '<font size="5">before signing</font>.</p>',
          ),
        ),
      ),
    );

    expect(find.byType(SelectableText), findsNWidgets(2));
    expect(find.text('Nurse terms'), findsOneWidget);
  });
}
