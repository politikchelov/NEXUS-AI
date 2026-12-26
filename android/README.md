# NEXUS Android agent

Native Kotlin app (not a WebView). Open `android/` in Android Studio with JDK 17 and Android SDK 35, then run `app`.

The app pairs with a one-use code from the NEXUS web panel and keeps its per-device token in app-private preferences. A visible foreground service polls only approved tasks. Implemented actions: battery percentage/charging status and a short vibration. The service can be stopped in the app; Android also shows its persistent notification.

For the Android emulator use `http://10.0.2.2:8765`. For a physical phone on the same trusted LAN, use the hub computer's LAN address. The development build permits cleartext HTTP for local networks; do not use it over the public internet. Configure HTTPS in production.

