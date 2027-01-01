# Building and testing

The source in this repository represents the early-access Android build 21 sources and separate Windows/Linux RC18 desktop development candidates. It is not a signed or packaged commercial release.

## Android

Use Flutter/Dart versions compatible with each app's pubspec.yaml (Dart ^3.14.3), Android SDK, JDK 17, and the checked-in Gradle wrapper and specified NDK. Run from mobile/ or assistant/ independently:

    flutter pub get
    flutter analyze
    flutter test
    flutter build apk --release

The release Gradle configuration intentionally leaves signing unset and uses the early-access suffix. Signing is performed separately by each distributor using their own key. Never commit signing properties or passwords. Do not overwrite an existing shop installation; use an isolated test device and synthetic data.

## Desktop

The Windows and Linux subtrees preserve their platform-specific source and packaging templates. Use native x64 CPython 3.13 and a disposable virtual environment. Read the platform dependency-policy.json for the reviewed versions and resolve them from official sources. Windows uses Tk; Linux requires a working system Tk installation. Test with synthetic data only. The desktop packaging templates are under each platform's packaging/ folder; the applications' entry points are source/inventory-system/main.py. The regression/ folders contain focused isolated tests; run tests in a disposable workspace after arranging the regression files with their source tree.

The desktop dependency policy requires a final patched Pillow >=13.1,<14. Do not replace this with the affected 13.0 release or skip verification. Neither native package nor commercial acceptance is established for RC18. Keep production signing and private build automation outside this repo.

## Website

Serve website/ with any local static HTTP server, or open index.html for a visual preview. Do not alter live downloads or deployment configuration using test data.

## Original visual assets

The bundled KanakkuPillai Chalk font is originally drawn from stroke geometry, not an external font. Logo and textures are project assets. Gradle wrapper binaries are upstream build tooling, not the KanakkuPillai application.

