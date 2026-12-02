import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../providers/auth_provider.dart';
import '../../routes/app_routes.dart';
import '../../widgets/custom_button.dart';

class VerifyEmailScreen extends StatefulWidget {
  const VerifyEmailScreen({super.key});

  @override
  State<VerifyEmailScreen> createState() => _VerifyEmailScreenState();
}

class _VerifyEmailScreenState extends State<VerifyEmailScreen> {
  bool _verified = false;

  Future<void> _confirm(String token) async {
    final success = await context.read<AuthProvider>().verifyEmail(token);
    if (success && mounted) setState(() => _verified = true);
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();
    final token = ModalRoute.of(context)?.settings.arguments as String?;
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(title: const Text('Verify email')),
      body: SafeArea(
        child: Center(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  _verified ? 'Email verified' : 'Confirm your email address',
                  style: theme.textTheme.headlineSmall,
                ),
                const SizedBox(height: 8),
                Text(_verified
                    ? 'You can now sign in to PlanNex.'
                    : token == null
                        ? 'This verification link is incomplete. Request another from the registration screen.'
                        : 'Confirm below to verify ownership of this email address.'),
                if (auth.errorMessage != null && !_verified) ...[
                  const SizedBox(height: 12),
                  Text(auth.errorMessage!,
                      style: TextStyle(color: theme.colorScheme.error)),
                ],
                const SizedBox(height: 20),
                if (!_verified && token != null)
                  CustomButton(
                    label: 'Confirm email',
                    loading: auth.isLoading,
                    onPressed: () => _confirm(token),
                  ),
                if (_verified || token == null)
                  TextButton(
                    onPressed: () => Navigator.pushNamedAndRemoveUntil(
                      context,
                      AppRoutes.login,
                      (route) => false,
                    ),
                    child: const Text('Back to sign in'),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
