import 'package:google_sign_in/google_sign_in.dart';

import '../core/constants/app_constants.dart';
import 'api_service.dart';

class GoogleAuthService {
  static Future<void>? _initialization;

  Future<String> authenticate({required String serverClientId}) async {
    final signIn = GoogleSignIn.instance;
    _initialization ??= signIn.initialize(
      clientId: AppConstants.googleIosClientId.isEmpty
          ? null
          : AppConstants.googleIosClientId,
      serverClientId: serverClientId,
    );
    await _initialization;

    if (!signIn.supportsAuthenticate()) {
      throw const ApiException(
          'Google sign-in is unavailable on this platform.');
    }

    try {
      await signIn.signOut();
      final account = await signIn.authenticate();
      final idToken = account.authentication.idToken;
      if (idToken == null || idToken.isEmpty) {
        throw const ApiException('Google did not return an ID token.');
      }
      return idToken;
    } on GoogleSignInException catch (error) {
      if (error.code == GoogleSignInExceptionCode.canceled) {
        throw const ApiException('Google sign-in was canceled.');
      }
      throw ApiException('Google sign-in failed (${error.code.name}).');
    }
  }

  Future<void> signOut() async {
    final initialization = _initialization;
    if (initialization == null) return;
    await initialization;
    await GoogleSignIn.instance.signOut();
  }
}
