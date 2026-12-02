import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../providers/auth_provider.dart';
import '../../routes/app_routes.dart';
import '../../widgets/custom_button.dart';

class ResetPasswordScreen extends StatefulWidget {
  const ResetPasswordScreen({super.key});

  @override
  State<ResetPasswordScreen> createState() => _ResetPasswordScreenState();
}

class _ResetPasswordScreenState extends State<ResetPasswordScreen> {
  final _formKey = GlobalKey<FormState>();
  final _passwordController = TextEditingController();
  final _confirmController = TextEditingController();
  bool _reset = false;

  @override
  void dispose() {
    _passwordController.dispose();
    _confirmController.dispose();
    super.dispose();
  }

  Future<void> _submit(String token) async {
    final success = await context.read<AuthProvider>().resetPassword(
          token: token,
          password: _passwordController.text,
        );
    if (success && mounted) setState(() => _reset = true);
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();
    final token = ModalRoute.of(context)?.settings.arguments as String?;
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(title: const Text('Reset password')),
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: Form(
              key: _formKey,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    _reset ? 'Password updated' : 'Choose a new password',
                    style: theme.textTheme.headlineSmall,
                  ),
                  const SizedBox(height: 8),
                  Text(_reset
                      ? 'Sign in using your new password.'
                      : token == null
                          ? 'This reset link is incomplete. Request a new one.'
                          : 'Use 8-128 characters, including a letter and a number.'),
                  if (!_reset && token != null) ...[
                    const SizedBox(height: 24),
                    TextFormField(
                      controller: _passwordController,
                      obscureText: true,
                      decoration:
                          const InputDecoration(labelText: 'New password'),
                      validator: (value) {
                        final password = value ?? '';
                        if (password.length < 8 || password.length > 128) {
                          return 'Use 8-128 characters.';
                        }
                        if (!RegExp(r'[A-Za-z]').hasMatch(password) ||
                            !RegExp(r'[0-9]').hasMatch(password)) {
                          return 'Include a letter and a number.';
                        }
                        return null;
                      },
                    ),
                    const SizedBox(height: 12),
                    TextFormField(
                      controller: _confirmController,
                      obscureText: true,
                      decoration:
                          const InputDecoration(labelText: 'Confirm password'),
                      validator: (value) => value != _passwordController.text
                          ? 'Passwords do not match.'
                          : null,
                    ),
                    if (auth.errorMessage != null) ...[
                      const SizedBox(height: 12),
                      Text(auth.errorMessage!,
                          style: TextStyle(color: theme.colorScheme.error)),
                    ],
                    const SizedBox(height: 20),
                    CustomButton(
                      label: 'Update password',
                      loading: auth.isLoading,
                      onPressed: () {
                        if (_formKey.currentState!.validate()) _submit(token);
                      },
                    ),
                  ],
                  if (_reset || token == null)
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
      ),
    );
  }
}
