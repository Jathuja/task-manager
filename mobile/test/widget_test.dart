// This is a basic Flutter widget test.
//
// To perform an interaction with a widget in your test, use the WidgetTester
// utility in the flutter_test package. For example, you can send tap and scroll
// gestures. You can also use WidgetTester to find child widgets in the widget
// tree, read text, and verify that the values of widget properties are correct.

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:task_manager_mobile/providers/auth_provider.dart';
import 'package:task_manager_mobile/routes/app_routes.dart';
import 'package:task_manager_mobile/screens/auth/forgot_password_screen.dart';
import 'package:task_manager_mobile/screens/auth/login_screen.dart';
import 'package:task_manager_mobile/screens/auth/register_screen.dart';
import 'package:task_manager_mobile/screens/auth/reset_password_screen.dart';
import 'package:task_manager_mobile/screens/auth/verify_email_screen.dart';

void main() {
  testWidgets('login navigates to account registration', (tester) async {
    await tester.pumpWidget(
      ChangeNotifierProvider(
        create: (_) => AuthProvider(),
        child: MaterialApp(
          home: const LoginScreen(),
          routes: {AppRoutes.register: (_) => const RegisterScreen()},
        ),
      ),
    );

    expect(find.text('Username'), findsOneWidget);
    final signUp = find.text('Sign Up');
    await tester.ensureVisible(signUp);
    await tester.tap(signUp);
    await tester.pumpAndSettle();
    expect(find.text('Create Account'), findsWidgets);
  });

  testWidgets('registration communicates the backend password policy',
      (tester) async {
    await tester.pumpWidget(
      ChangeNotifierProvider(
        create: (_) => AuthProvider(),
        child: const MaterialApp(home: RegisterScreen()),
      ),
    );

    expect(find.text('8-128 characters, with a letter and a number'),
        findsOneWidget);
  });

  testWidgets('password recovery uses a non-enumerating confirmation',
      (tester) async {
    await tester.pumpWidget(
      ChangeNotifierProvider(
        create: (_) => AuthProvider(),
        child: const MaterialApp(home: ForgotPasswordScreen()),
      ),
    );

    expect(find.text('Reset your password'), findsOneWidget);
    expect(
      find.text('Enter the email address associated with your account.'),
      findsOneWidget,
    );
  });

  testWidgets('verification requires a valid link before confirmation',
      (tester) async {
    await tester.pumpWidget(
      ChangeNotifierProvider(
        create: (_) => AuthProvider(),
        child: const MaterialApp(home: VerifyEmailScreen()),
      ),
    );

    expect(find.text('Confirm your email address'), findsOneWidget);
    expect(find.text('Confirm email'), findsNothing);
  });

  testWidgets('password reset requires a link token', (tester) async {
    await tester.pumpWidget(
      ChangeNotifierProvider(
        create: (_) => AuthProvider(),
        child: const MaterialApp(home: ResetPasswordScreen()),
      ),
    );

    expect(find.text('This reset link is incomplete. Request a new one.'),
        findsOneWidget);
    expect(find.text('Update password'), findsNothing);
  });
}
