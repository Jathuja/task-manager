import 'dart:async';

import 'package:app_links/app_links.dart';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'core/theme/app_theme.dart';
import 'providers/auth_provider.dart';
import 'providers/task_provider.dart';
import 'providers/project_provider.dart';
import 'providers/theme_provider.dart';
import 'routes/app_routes.dart';
import 'screens/auth/login_screen.dart';
import 'screens/auth/register_screen.dart';
import 'screens/auth/forgot_password_screen.dart';
import 'screens/auth/reset_password_screen.dart';
import 'screens/auth/verify_email_screen.dart';
import 'screens/main_shell.dart';
import 'screens/tasks/task_detail_screen.dart';
import 'screens/tasks/create_task_screen.dart';
import 'screens/projects/project_detail_screen.dart';
import 'screens/projects/create_project_screen.dart';

final GlobalKey<NavigatorState> appNavigatorKey = GlobalKey<NavigatorState>();
String? _lastDeepLinkKey;

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  unawaited(_registerDeepLinks());
  runApp(const TaskManagerApp());
}

Future<void> _registerDeepLinks() async {
  final appLinks = AppLinks();
  appLinks.uriLinkStream.listen(
    _handleDeepLink,
    onError: (Object _, StackTrace __) {},
  );
  final initialLink = await appLinks.getInitialLink();
  if (initialLink != null) _handleDeepLink(initialLink);
}

void _handleDeepLink(Uri uri) {
  final path = uri.path.isEmpty ? '/${uri.host}' : uri.path;
  final route = switch (path.split('/').last) {
    'verify-email' => AppRoutes.verifyEmail,
    'reset-password' => AppRoutes.resetPassword,
    _ => null,
  };
  final token = uri.queryParameters['token']?.trim();
  if (route == null ||
      token == null ||
      token.length < 16 ||
      token.length > 256) {
    return;
  }

  final linkKey = '$route:${token.hashCode}';
  if (_lastDeepLinkKey == linkKey) return;
  _lastDeepLinkKey = linkKey;
  WidgetsBinding.instance.addPostFrameCallback((_) {
    appNavigatorKey.currentState?.pushNamed(route, arguments: token);
  });
}

class TaskManagerApp extends StatelessWidget {
  const TaskManagerApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MultiProvider(
      providers: [
        ChangeNotifierProvider(create: (_) => AuthProvider()),
        ChangeNotifierProvider(create: (_) => TaskProvider()),
        ChangeNotifierProvider(create: (_) => ProjectProvider()),
        ChangeNotifierProvider(create: (_) => ThemeProvider()..loadTheme()),
      ],
      child: Builder(
        builder: (ctx) {
          final themeProvider = ctx.watch<ThemeProvider>();
          return MaterialApp(
            navigatorKey: appNavigatorKey,
            title: 'Task Manager',
            debugShowCheckedModeBanner: false,
            theme: AppTheme.lightTheme,
            darkTheme: AppTheme.darkTheme,
            themeMode: themeProvider.themeMode,
            home: const _AuthGate(),
            routes: {
              AppRoutes.login: (_) => const LoginScreen(),
              AppRoutes.register: (_) => const RegisterScreen(),
              AppRoutes.forgotPassword: (_) => const ForgotPasswordScreen(),
              AppRoutes.resetPassword: (_) => const ResetPasswordScreen(),
              AppRoutes.verifyEmail: (_) => const VerifyEmailScreen(),
              AppRoutes.home: (_) => const MainShell(),
              AppRoutes.createTask: (_) => const CreateTaskScreen(),
              AppRoutes.taskDetail: (_) => const TaskDetailScreen(),
              AppRoutes.createProject: (_) => const CreateProjectScreen(),
              AppRoutes.projectDetail: (_) => const ProjectDetailScreen(),
            },
          );
        },
      ),
    );
  }
}

/// Decides whether to show the login screen or the main app.
/// Tries to auto-login from stored token on first load.
class _AuthGate extends StatefulWidget {
  const _AuthGate();
  @override
  State<_AuthGate> createState() => _AuthGateState();
}

class _AuthGateState extends State<_AuthGate> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback(
      (_) => context.read<AuthProvider>().tryAutoLogin(),
    );
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();

    if (auth.status == AuthStatus.initial) {
      return const Scaffold(
        body: Center(
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              CircularProgressIndicator(),
              SizedBox(height: 16),
              Text('Loading...', style: TextStyle(fontWeight: FontWeight.w600)),
            ],
          ),
        ),
      );
    }

    if (auth.isAuthenticated) return const MainShell();
    return const LoginScreen();
  }
}
