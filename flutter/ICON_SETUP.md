# Launcher icon setup

The source icon is `assets/branding/app_icon.png`, configured in `pubspec.yaml` with `flutter_launcher_icons` for Android and iOS. Regenerate platform icon assets with:

```sh
dart run flutter_launcher_icons
```

This checkout currently contains Flutter `lib/`, `test/`, and `pubspec.yaml` only; Android and iOS runner directories are not checked in, so platform-specific generated icon files will be produced when those runner directories are added. Replace the generic source image with the organization-provided square logo and rerun the generator to brand installed app icons. The admin-uploaded logo is served dynamically in the app and does not itself change a built-in launcher icon.
