import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import '../core/constants/app_constants.dart';
import '../models/user.dart';
import '../services/api_service.dart';
import '../services/auth_service.dart';
import '../services/google_auth_service.dart';

enum AuthStatus { initial, loading, authenticated, unauthenticated }

class AuthProvider extends ChangeNotifier {
  AuthProvider({
    AuthService? authService,
    FlutterSecureStorage? storage,
    GoogleAuthService? googleAuthService,
  })  : _authService = authService ?? AuthService(),
        _storage = storage ?? const FlutterSecureStorage(),
        _googleAuthService = googleAuthService ?? GoogleAuthService() {
    _authService.api.setRefreshAccessTokenCallback(_refreshAccessToken);
  }

  final AuthService _authService;
  final FlutterSecureStorage _storage;
  final GoogleAuthService _googleAuthService;

  AuthStatus _status = AuthStatus.initial;
  UserModel? _user;
  String? _errorMessage;
  String? _pendingVerificationEmail;

  AuthStatus get status => _status;
  UserModel? get user => _user;
  String? get errorMessage => _errorMessage;
  String? get pendingVerificationEmail => _pendingVerificationEmail;
  bool get isLoading => _status == AuthStatus.loading;
  bool get isAuthenticated => _status == AuthStatus.authenticated;

  /// Called on app start – restore token from secure storage
  Future<void> tryAutoLogin() async {
    final refreshToken = await _storage.read(key: AppConstants.refreshTokenKey);
    if (refreshToken == null) {
      await _storage.delete(key: AppConstants.tokenKey);
      _status = AuthStatus.unauthenticated;
      notifyListeners();
      return;
    }
    try {
      final token = await _refreshAccessToken();
      if (token == null) {
        throw const ApiException(
            'Your session could not be restored. Please sign in again.');
      }
      _user = await _authService.getMe();
      _status = AuthStatus.authenticated;
    } on ApiException catch (error) {
      _errorMessage = error.message;
      _status = AuthStatus.unauthenticated;
    } catch (_) {
      _status = AuthStatus.unauthenticated;
    }
    notifyListeners();
  }

  Future<bool> login(String username, String password) async {
    _status = AuthStatus.loading;
    _errorMessage = null;
    notifyListeners();
    try {
      final tokens = await _authService.login(username, password);
      await _persistTokens(tokens);
      _user = await _authService.getMe();
      _status = AuthStatus.authenticated;
      notifyListeners();
      return true;
    } on ApiException catch (e) {
      _errorMessage = e.message;
      _status = AuthStatus.unauthenticated;
      notifyListeners();
      return false;
    }
  }

  Future<bool> loginWithGoogle() async {
    _status = AuthStatus.loading;
    _errorMessage = null;
    notifyListeners();
    try {
      final serverClientId = await _authService.googleServerClientId();
      final idToken = await _googleAuthService.authenticate(
        serverClientId: serverClientId,
      );
      final tokens = await _authService.googleMobileAuth(idToken);
      await _persistTokens(tokens);
      _user = await _authService.getMe();
      _status = AuthStatus.authenticated;
      notifyListeners();
      return true;
    } on ApiException catch (error) {
      _errorMessage = error.message;
    } catch (_) {
      _errorMessage = 'Google sign-in failed. Please try again.';
    }
    _status = AuthStatus.unauthenticated;
    notifyListeners();
    return false;
  }

  Future<bool> linkGoogleAccount() async {
    _errorMessage = null;
    try {
      final serverClientId = await _authService.googleServerClientId();
      final idToken = await _googleAuthService.authenticate(
        serverClientId: serverClientId,
      );
      _user = await _authService.linkGoogleAccount(idToken);
      notifyListeners();
      return true;
    } on ApiException catch (error) {
      _errorMessage = error.message;
    } catch (_) {
      _errorMessage = 'Unable to link this Google account.';
    }
    notifyListeners();
    return false;
  }

  Future<bool> updateProfile({
    String? fullName,
    String? department,
    String? email,
    String? oldPassword,
  }) async {
    _errorMessage = null;
    try {
      _user = await _authService.updateProfile(
        fullName: fullName,
        department: department,
        email: email,
        oldPassword: oldPassword,
      );
      notifyListeners();
      return true;
    } on ApiException catch (error) {
      _errorMessage = error.message;
      notifyListeners();
      return false;
    }
  }

  Future<bool> changePassword({
    required String oldPassword,
    required String newPassword,
  }) async {
    _errorMessage = null;
    try {
      await _authService.updateProfile(
        oldPassword: oldPassword,
        newPassword: newPassword,
      );
      await _clearLocalSession();
      _errorMessage = 'Password changed. Sign in again with your new password.';
      notifyListeners();
      return true;
    } on ApiException catch (error) {
      _errorMessage = error.message;
      notifyListeners();
      return false;
    }
  }

  Future<bool> uploadProfilePicture({
    required Uint8List bytes,
    required String filename,
  }) async {
    _errorMessage = null;
    try {
      _user = await _authService.uploadProfilePicture(
        bytes: bytes,
        filename: filename,
      );
      notifyListeners();
      return true;
    } on ApiException catch (error) {
      _errorMessage = error.message;
      notifyListeners();
      return false;
    }
  }

  Future<bool> removeProfilePicture() async {
    _errorMessage = null;
    try {
      _user = await _authService.removeProfilePicture();
      notifyListeners();
      return true;
    } on ApiException catch (error) {
      _errorMessage = error.message;
      notifyListeners();
      return false;
    }
  }

  Future<bool> register({
    required String username,
    required String email,
    required String password,
  }) async {
    _status = AuthStatus.loading;
    _errorMessage = null;
    notifyListeners();
    try {
      await _authService.register(
          username: username, email: email, password: password);
      _pendingVerificationEmail = email;
      _status = AuthStatus.unauthenticated;
      notifyListeners();
      return true;
    } on ApiException catch (e) {
      _errorMessage = e.message;
      _status = AuthStatus.unauthenticated;
      notifyListeners();
      return false;
    }
  }

  Future<void> logout({bool revokeAll = false}) async {
    final refreshToken = await _storage.read(key: AppConstants.refreshTokenKey);
    var remotelyRevoked = false;
    try {
      await _authService.logout(
          refreshToken: refreshToken, revokeAll: revokeAll);
      remotelyRevoked = true;
    } catch (_) {
      _errorMessage =
          'Signed out on this device; remote session revocation could not be confirmed.';
    } finally {
      await _clearLocalSession();
      try {
        await _googleAuthService.signOut();
      } catch (_) {}
    }
    if (remotelyRevoked) _errorMessage = null;
  }

  Future<void> _clearLocalSession() async {
    await _storage.delete(key: AppConstants.tokenKey);
    await _storage.delete(key: AppConstants.refreshTokenKey);
    _authService.api.setToken(null);
    _user = null;
    _status = AuthStatus.unauthenticated;
    notifyListeners();
  }

  Future<void> _persistTokens(SessionTokens tokens) async {
    final refreshToken = tokens.refreshToken;
    if (refreshToken == null || refreshToken.isEmpty) {
      throw const ApiException('The server did not issue a refresh token.');
    }
    await _storage.write(
        key: AppConstants.refreshTokenKey, value: refreshToken);
    await _storage.delete(key: AppConstants.tokenKey);
    _authService.api.setToken(tokens.accessToken);
  }

  Future<String?> _refreshAccessToken() async {
    final refreshToken = await _storage.read(key: AppConstants.refreshTokenKey);
    if (refreshToken == null) return null;
    try {
      final tokens = await _authService.refresh(refreshToken);
      await _persistTokens(tokens);
      return tokens.accessToken;
    } on ApiException catch (error) {
      if (error.statusCode == 401) {
        await _storage.delete(key: AppConstants.refreshTokenKey);
        _authService.api.setToken(null);
      }
      return null;
    }
  }

  Future<bool> verifyEmail(String token) async {
    _errorMessage = null;
    try {
      await _authService.verifyEmail(token);
      _pendingVerificationEmail = null;
      notifyListeners();
      return true;
    } on ApiException catch (error) {
      _errorMessage = error.message;
      notifyListeners();
      return false;
    }
  }

  Future<bool> resendVerification(String email) async {
    _errorMessage = null;
    try {
      await _authService.resendVerification(email);
      notifyListeners();
      return true;
    } on ApiException catch (error) {
      _errorMessage = error.message;
      notifyListeners();
      return false;
    }
  }

  Future<bool> requestPasswordReset(String email) async {
    _errorMessage = null;
    try {
      await _authService.requestPasswordReset(email);
      notifyListeners();
      return true;
    } on ApiException catch (error) {
      _errorMessage = error.message;
      notifyListeners();
      return false;
    }
  }

  Future<bool> resetPassword(
      {required String token, required String password}) async {
    _errorMessage = null;
    try {
      await _authService.resetPassword(token: token, password: password);
      await _clearLocalSession();
      return true;
    } on ApiException catch (error) {
      _errorMessage = error.message;
      notifyListeners();
      return false;
    }
  }

  Future<void> refreshUser() async {
    try {
      _user = await _authService.getMe();
      notifyListeners();
    } catch (_) {}
  }

  void clearError() {
    _errorMessage = null;
    notifyListeners();
  }
}
