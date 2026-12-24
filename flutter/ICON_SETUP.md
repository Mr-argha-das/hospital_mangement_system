# WeCare branding and Android APK

- `assets/branding/wecare_logo.jpg` is the supplied WeCare Home Healthcare Services logo. It is shown on the splash and login screens; the bundled asset is used directly on login so a server-side logo setting cannot replace the requested app branding.
- `assets/branding/app_icon.png` is a square, white-background launcher-icon composition made from that logo. `flutter_launcher_icons` is configured to use it for Android.

The repository does not check in generated Android/iOS runner folders. The `Build Android APK` GitHub Actions workflow creates the Android runner, generates the launcher icons, and builds a release APK. Push to an Arena branch to start a build, or run the workflow manually from GitHub Actions. Download the `WeCare-APK` artifact from the completed workflow run; it contains `app-release.apk`.

To build locally with Flutter and Android SDK installed:

```sh
cd flutter
flutter create --platforms=android --org com.wecarehhcs --project-name wecare_newapp .
flutter pub get
dart run flutter_launcher_icons
flutter build apk --release --dart-define=API_BASE_URL=https://wecarehhcs.in
```
