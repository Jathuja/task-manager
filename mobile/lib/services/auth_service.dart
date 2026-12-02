import 'dart:typed_data';

import '../core/constants/app_constants.dart';
import '../models/user.dart';
import 'api_service.dart';

class AuthService {
  AuthService({ApiService? api}) : _api = api ?? ApiService.instance;

  final ApiService _api;

  ApiService get api => _api;

  Future<SessionTokens> _sessionRequest(Future<dynamic> request) async {
    final response = await request;
    if (response is! Map<String, dynamic>) {
      throw const ApiException(
          'The server returned an invalid session response.');
    }
    return SessionTokens.fromJson(response);
  }

  /// Login – backend uses OAuth2 form encoding, not JSON
  Future<SessionTokens> login(String username, String password) =>
      _sessionRequest(_api.postForm(AppConstants.loginEndpoint, {
        'username': username,
        'password': password,
      }));

  Future<SessionTokens> refresh(String refreshToken) => _sessionRequest(
        _api.post(
            AppConstants.refreshEndpoint, {'refresh_token': refreshToken}),
      );

  Future<String> googleServerClientId() async {
    final response = await _api.get(AppConstants.googleAuthStatusEndpoint);
    if (response is! Map<String, dynamic> ||
        response['configured'] != true ||
        response['client_id'] is! String ||
        (response['client_id'] as String).isEmpty) {
      throw const ApiException(
          'Google sign-in is not configured for this service.');
    }
    return response['client_id'] as String;
  }

  Future<SessionTokens> googleMobileAuth(String idToken) => _sessionRequest(
        _api.post(AppConstants.googleMobileEndpoint, {'id_token': idToken}),
      );

  Future<UserModel> linkGoogleAccount(String idToken) async {
    final response =
        await _api.post(AppConstants.googleLinkEndpoint, {'id_token': idToken});
    return UserModel.fromJson(response as Map<String, dynamic>);
  }

  Future<void> logout({String? refreshToken, bool revokeAll = false}) async {
    await _api.post(AppConstants.logoutEndpoint, {
      if (refreshToken != null) 'refresh_token': refreshToken,
      if (revokeAll) 'revoke_all': true,
    });
  }

  Future<UserModel> register({
    required String username,
    required String email,
    required String password,
  }) async {
    final data = await _api.post(AppConstants.registerEndpoint, {
      'username': username,
      'email': email,
      'password': password,
    });
    return UserModel.fromJson(data as Map<String, dynamic>);
  }

  Future<UserModel> getMe() async {
    final data = await _api.get(AppConstants.meEndpoint);
    return UserModel.fromJson(data as Map<String, dynamic>);
  }

  Future<UserModel> uploadProfilePicture({
    required Uint8List bytes,
    required String filename,
  }) async {
    await _api.postFile(
      AppConstants.profilePictureEndpoint,
      bytes: bytes,
      filename: filename,
    );
    return getMe();
  }

  Future<UserModel> removeProfilePicture() async {
    final response = await _api.put(
      AppConstants.updateUserEndpoint,
      {'profile_picture_url': null},
    );
    return UserModel.fromJson(response as Map<String, dynamic>);
  }

  Future<void> verifyEmail(String token) async {
    await _api.post(AppConstants.verifyEmailEndpoint, {'token': token});
  }

  Future<void> resendVerification(String email) async {
    await _api.post(AppConstants.resendVerificationEndpoint, {'email': email});
  }

  Future<void> requestPasswordReset(String email) async {
    await _api.post(AppConstants.forgotPasswordEndpoint, {'email': email});
  }

  Future<void> resetPassword(
      {required String token, required String password}) async {
    await _api.post(AppConstants.resetPasswordEndpoint, {
      'token': token,
      'new_password': password,
    });
  }

  Future<UserModel> updateProfile({
    String? fullName,
    String? email,
    String? oldPassword,
    String? newPassword,
    String? department,
    String? role,
  }) async {
    final body = <String, dynamic>{};
    if (fullName != null) body['full_name'] = fullName;
    if (email != null) body['email'] = email;
    if (oldPassword != null) body['old_password'] = oldPassword;
    if (newPassword != null) body['password'] = newPassword;
    if (department != null) body['department'] = department;
    if (role != null) body['role'] = role;
    final response = await _api.put(AppConstants.updateUserEndpoint, body);
    return UserModel.fromJson(response as Map<String, dynamic>);
  }
}

class SessionTokens {
  const SessionTokens({required this.accessToken, this.refreshToken});

  final String accessToken;
  final String? refreshToken;

  factory SessionTokens.fromJson(Map<String, dynamic> json) {
    final accessToken = json['access_token'];
    final refreshToken = json['refresh_token'];
    if (accessToken is! String || accessToken.isEmpty) {
      throw const ApiException('The server returned an invalid access token.');
    }
    if (refreshToken != null && refreshToken is! String) {
      throw const ApiException('The server returned an invalid refresh token.');
    }
    return SessionTokens(
      accessToken: accessToken,
      refreshToken: refreshToken as String?,
    );
  }
}
