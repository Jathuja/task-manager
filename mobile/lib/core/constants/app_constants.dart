// API Base URL – change this to match your environment
// Android Emulator: http://10.0.2.2:8000  (maps to host machine's localhost)
// Physical device: http://<YOUR_LAN_IP>:8000  (e.g. http://192.168.1.5:8000)
// Production:      https://your-api.com

import 'package:flutter/foundation.dart';

class AppConstants {
  // ──────────────────────────────────────────────
  // API Configuration
  // ──────────────────────────────────────────────
  static const String _configuredBaseUrl =
      String.fromEnvironment('API_BASE_URL');

  static String get baseUrl {
    final configuredUrl = _configuredBaseUrl.trim();
    final defaultUrl = kIsWeb
        ? 'http://127.0.0.1:8000'
        : defaultTargetPlatform == TargetPlatform.android
            ? 'http://10.0.2.2:8000'
            : 'http://127.0.0.1:8000';
    final uri = Uri.tryParse(
      configuredUrl.isEmpty ? defaultUrl : configuredUrl,
    );

    if (uri == null ||
        !uri.hasAuthority ||
        uri.host.isEmpty ||
        !const {'http', 'https'}.contains(uri.scheme) ||
        uri.userInfo.isNotEmpty ||
        uri.hasQuery ||
        uri.hasFragment) {
      throw StateError(
          'API_BASE_URL must be an HTTP(S) URL without credentials or query parameters.');
    }
    if (kReleaseMode && uri.scheme != 'https') {
      throw StateError('Release builds require an HTTPS API_BASE_URL.');
    }

    return uri
        .replace(path: uri.path.replaceFirst(RegExp(r'/+$'), ''))
        .toString();
  }

  // Auth endpoints
  static const String loginEndpoint = '/login';
  static const String registerEndpoint = '/register';
  static const String refreshEndpoint = '/auth/refresh';
  static const String logoutEndpoint = '/auth/logout';
  static const String verifyEmailEndpoint = '/auth/verify-email';
  static const String resendVerificationEndpoint = '/auth/resend-verification';
  static const String forgotPasswordEndpoint = '/forgot-password';
  static const String resetPasswordEndpoint = '/reset-password';
  static const String googleAuthStatusEndpoint = '/auth/google/status';
  static const String googleMobileEndpoint = '/auth/google/mobile';
  static const String googleLinkEndpoint = '/auth/google/link';
  static const String googleIosClientId =
      String.fromEnvironment('GOOGLE_IOS_CLIENT_ID');
  static const String meEndpoint = '/users/me';
  static const String updateUserEndpoint = '/users/update';
  static const String profilePictureEndpoint = '/users/profile-picture';

  // Task endpoints
  static const String tasksEndpoint = '/api/v1/tasks';

  // Project endpoints
  static const String projectsEndpoint = '/api/v1/projects';

  // Alert endpoints
  static const String alertsEndpoint = '/api/v1/alerts';

  // Analytics
  static const String analyticsEndpoint = '/analytics/monthly-tasks';

  // ──────────────────────────────────────────────
  // Secure Storage Keys
  // ──────────────────────────────────────────────
  static const String tokenKey = 'auth_token';
  static const String refreshTokenKey = 'refresh_token';
  static const String usernameKey = 'username';

  // ──────────────────────────────────────────────
  // Task status values (match backend)
  // ──────────────────────────────────────────────
  static const String statusTodo = 'todo';
  static const String statusInProgress = 'in-progress';
  static const String statusDone = 'done';

  // ──────────────────────────────────────────────
  // Task priority values (match backend)
  // ──────────────────────────────────────────────
  static const String priorityHigh = 'high';
  static const String priorityMedium = 'medium';
  static const String priorityLow = 'low';

  // ──────────────────────────────────────────────
  // Timeouts
  // ──────────────────────────────────────────────
  static const Duration requestTimeout = Duration(seconds: 15);
}
