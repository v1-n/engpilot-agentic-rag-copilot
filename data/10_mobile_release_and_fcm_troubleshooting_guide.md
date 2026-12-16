## Flutter Mobile App Release &amp; FCM Troubleshooting Guide

Document ID: MOB-GUIDE-10 | Service: mobile-flutter | Audience: developer, sre\_admin

Platform: Flutter 3.x / Dart / Android APK (v1.1.0) | Target Backend: Render Production

## 1. Symptom: App Freezes on Splash Screen (`Outfit-Regular` Font Error)

## Log Signature (Flutter DevTools / Logcat):

Error: google\_fonts was unable to load font Outfit-Regular because the following exception

occurred: Exception: GoogleFonts.config.allowRuntimeFetching is false but font Outfit-Regular was not found in the application assets. Ensure Outfit-Regular.ttf exists in a folder

that is included in your pubspec's assets.

## Root Cause:

GoogleFonts.config.allowRuntimeFetching = false was added in lib/main.dart to prevent runtime

font HTTP requests from stalling the main thread. However, AppTheme called GoogleFonts.outfitTextTheme(...) while no local Outfit-*.ttf files were bundled in pubspec.yaml. This threw an uncaught exception during the very first widget frame build, leaving AuthGate stuck visually

on \_SplashScreen.

## Permanent Fix:

1. Download Outfit-Regular.ttf, Outfit-Medium.ttf, Outfit-SemiBold.ttf, and OutfitBold.ttf into fraudguard-mobile/assets/fonts/.
2. Declare - assets/fonts/ under flutter.assets in pubspec.yaml.
3. Remove GoogleFonts.config.allowRuntimeFetching = false; and the unused import from lib/main.dart.
4. Run flutter analyze (0 issues) and rebuild APK (Note: hot reload alone cannot package newly added pubspec.yaml assets; a full restart/rebuild is mandatory).

## 2. API Endpoint &amp; Stale Localhost Cache Purge

In lib/core/constants/api\_constants.dart, productionUrl points to https://fraudguard-backendg3e4.onrender.com/api/v1. Because earlier test builds stored LAN/localhost URLs in SharedPreferences (key custom\_base\_url), ApiConstants.getBaseUrl() explicitly checks and purges saved URLs containing localhost, 127.0.0.1, or stale LAN IPs so production APKs never silently hit dead local addresses.

## 3. Timeout Tuning for Mobile &amp; Cloud Cold Starts

- Standard API calls in ApiClient use timeoutDuration = Duration(seconds: 35) (increased from 12s to survive Render free-tier spin-ups and slower 4G/5G handshakes).
- Evidence upload requests use uploadTimeoutDuration = Duration(seconds: 90).

## 4. Firebase Cloud Messaging (FCM v1) Requirements

- On launch, FcmService().initialize() requests notification permissions and obtains the device registration token.
- AuthProvider.login() blocks login if fcmToken is null/empty, ensuring every active session
- can receive real-time alerts (`claim.submitted`, `ai.analysis.ready`, `claim.approved`, `claim.rejected`).
- Tapping an in-app notification deep-links directly to ClaimDetailScreen, InvestigationDetailScreen, or AdminClaimDetailScreen based on user role.

## 5. Release APK Build &amp; GitHub Distribution Checklist

1. Verify backend GET /api/v1/health and AI service GET /health both return 200 OK.
2. Run flutter build apk --release inside fraudguard-mobile/ (produces ~59 MB release APK).
3. Rename/copy output to FraudGuard-v1.1.0.apk and upload to the GitHub Release asset matching the download badge link in README.md.