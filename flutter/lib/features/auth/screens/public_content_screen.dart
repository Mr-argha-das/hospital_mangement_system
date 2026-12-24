import 'package:flutter/material.dart';
import 'package:wecare_newapp/config/api.dart';
import 'package:wecare_newapp/features/auth/models/auth_models.dart';
import 'package:wecare_newapp/features/auth/services/auth_service.dart';

/// Displays the latest public content maintained in the admin panel.
class PublicContentScreen extends StatefulWidget {
  const PublicContentScreen({super.key, required this.section});

  final String section;

  @override
  State<PublicContentScreen> createState() => _PublicContentScreenState();
}

class _PublicContentScreenState extends State<PublicContentScreen> {
  late final Future<PublicSettings> _settings = AuthService().publicSettings();

  String _plainText(String html) => html
      .replaceAll(RegExp(r'<br\s*/?>', caseSensitive: false), '\n')
      .replaceAll(RegExp(r'</(p|div|h[1-6]|li|blockquote)>', caseSensitive: false), '\n\n')
      .replaceAll(RegExp(r'<[^>]*>'), '')
      .replaceAll('&nbsp;', ' ')
      .replaceAll('&amp;', '&')
      .replaceAll('&lt;', '<')
      .replaceAll('&gt;', '>')
      .replaceAll('&quot;', '"')
      .trim();

  String _imageUrl(String path) {
    final value = path.trim();
    if (value.startsWith('https://') || value.startsWith('http://')) return value;
    final base = Uri.parse(kApiBaseUrl);
    return base.resolve(value).toString();
  }

  @override
  Widget build(BuildContext context) {
    final section = switch (widget.section) {
      'terms' => 'terms',
      'privacy' => 'privacy',
      _ => 'about',
    };
    final title = switch (section) {
      'terms' => 'Terms of service',
      'privacy' => 'Privacy policy',
      _ => 'About us',
    };
    return Scaffold(
      appBar: AppBar(title: Text(title)),
      body: SafeArea(
        child: FutureBuilder<PublicSettings>(
          future: _settings,
          builder: (context, snapshot) {
            if (snapshot.connectionState != ConnectionState.done) {
              return const Center(child: CircularProgressIndicator());
            }
            if (snapshot.hasError || !snapshot.hasData) {
              return const Center(child: Text('Content is currently unavailable.'));
            }
            final settings = snapshot.data!;
            final html = switch (section) {
              'terms' => settings.termsHtml,
              'privacy' => settings.privacyHtml,
              _ => settings.aboutHtml,
            };
            final body = _plainText(html);
            return ListView(
              padding: const EdgeInsets.all(24),
              children: [
                Text(
                  section == 'about' && settings.aboutHeading.trim().isNotEmpty
                      ? settings.aboutHeading
                      : settings.companyName,
                  style: Theme.of(context).textTheme.titleLarge,
                ),
                if (section == 'about' && settings.aboutImagePath.trim().isNotEmpty) ...[
                  const SizedBox(height: 16),
                  ClipRRect(
                    borderRadius: BorderRadius.circular(16),
                    child: Image.network(
                      _imageUrl(settings.aboutImagePath),
                      height: 240,
                      width: double.infinity,
                      fit: BoxFit.cover,
                      errorBuilder: (_, __, ___) => const SizedBox.shrink(),
                    ),
                  ),
                ],
                if (section == 'about' && settings.aboutDescription.trim().isNotEmpty) ...[
                  const SizedBox(height: 16),
                  Text(settings.aboutDescription,
                      style: Theme.of(context).textTheme.bodyLarge),
                ],
                const SizedBox(height: 16),
                Text(body.isEmpty
                    ? (section == 'about' && settings.aboutDescription.trim().isNotEmpty
                        ? ''
                        : 'No content has been published yet.')
                    : body,
                    style: Theme.of(context).textTheme.bodyLarge),
              ],
            );
          },
        ),
      ),
    );
  }
}
