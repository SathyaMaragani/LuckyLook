# LuckyLook on the phone

Chat with your own PC from Android, answer its Allow requests, and see the phone's battery, storage and memory.
The PC side is `../link.py`; everything goes through your own Tailscale.

- Build: `flutter build apk --release` (needs the Android SDK), then `adb install -r build/app/outputs/flutter-apk/app-release.apk`
- Test: `flutter test` (runs the real app against the real `link.py`)
- Pair: LuckyLook on the PC › Settings › Phone › Show code
