import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:provider/provider.dart';
import '../../core/theme/app_theme.dart';
import '../../providers/auth_provider.dart';
import '../../providers/task_provider.dart';
import '../../providers/theme_provider.dart';
import '../../routes/app_routes.dart';

class ProfileScreen extends StatefulWidget {
  const ProfileScreen({super.key});
  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> {
  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();
    final tasks = context.watch<TaskProvider>();
    final themeProvider = context.watch<ThemeProvider>();
    final user = auth.user;
    final theme = Theme.of(context);

    final total = tasks.tasks.length;
    final completed = tasks.completedTasks.length;

    return Scaffold(
      appBar: AppBar(title: const Text('Profile')),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(20),
        child: Column(
          children: [
            // Avatar + Name
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(24),
              decoration: BoxDecoration(
                gradient: LinearGradient(
                  colors: [AppTheme.primaryColor, const Color(0xFF8B5CF6)],
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                ),
                borderRadius: BorderRadius.circular(20),
              ),
              child: Column(
                children: [
                  GestureDetector(
                    onTap: () => _showAvatarActions(context, auth),
                    child: Stack(
                      clipBehavior: Clip.none,
                      children: [
                        CircleAvatar(
                          radius: 36,
                          backgroundColor: Colors.white.withValues(alpha: 0.2),
                          backgroundImage: user?.profilePictureUrl == null
                              ? null
                              : NetworkImage(user!.profilePictureUrl!),
                          child: user?.profilePictureUrl != null
                              ? null
                              : Text(
                                  user?.initials ?? 'U',
                                  style: const TextStyle(
                                      color: Colors.white,
                                      fontSize: 28,
                                      fontWeight: FontWeight.w800),
                                ),
                        ),
                        Positioned(
                          right: -2,
                          bottom: -2,
                          child: DecoratedBox(
                            decoration: const BoxDecoration(
                              color: Colors.white,
                              shape: BoxShape.circle,
                            ),
                            child: Padding(
                              padding: const EdgeInsets.all(5),
                              child: Icon(
                                user?.profilePictureUrl == null
                                    ? Icons.add_a_photo_outlined
                                    : Icons.edit_outlined,
                                size: 14,
                                color: AppTheme.primaryColor,
                              ),
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 12),
                  Text(user?.displayName ?? 'User',
                      style: const TextStyle(
                          color: Colors.white,
                          fontSize: 20,
                          fontWeight: FontWeight.w700)),
                  const SizedBox(height: 2),
                  Text(user?.email ?? '',
                      style: TextStyle(
                          color: Colors.white.withValues(alpha: 0.75),
                          fontSize: 13)),
                  const SizedBox(height: 16),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      _WhiteStat('$total', 'Tasks'),
                      Container(
                          width: 1,
                          height: 32,
                          color: Colors.white.withValues(alpha: 0.3),
                          margin: const EdgeInsets.symmetric(horizontal: 20)),
                      _WhiteStat('$completed', 'Completed'),
                      Container(
                          width: 1,
                          height: 32,
                          color: Colors.white.withValues(alpha: 0.3),
                          margin: const EdgeInsets.symmetric(horizontal: 20)),
                      _WhiteStat('${total - completed}', 'Pending'),
                    ],
                  ),
                ],
              ),
            ),
            const SizedBox(height: 24),

            // Settings tiles
            _SectionLabel('Account'),
            _Tile(
              icon: Icons.account_circle_outlined,
              label: user?.authProvider.contains('google') == true
                  ? 'Google account connected'
                  : 'Connect Google account',
              trailing: user?.authProvider.contains('google') == true
                  ? const Icon(Icons.check_circle_outline_rounded)
                  : null,
              onTap: user?.authProvider.contains('google') == true
                  ? null
                  : () async {
                      final linked = await auth.linkGoogleAccount();
                      if (!context.mounted) return;
                      ScaffoldMessenger.of(context).showSnackBar(
                        SnackBar(
                          content: Text(linked
                              ? 'Google account connected.'
                              : auth.errorMessage ??
                                  'Unable to connect Google account.'),
                        ),
                      );
                    },
            ),
            _Tile(
              icon: Icons.person_outline_rounded,
              label: 'Edit Profile',
              onTap: () => _showEditProfile(context, auth),
            ),
            _Tile(
              icon: Icons.lock_outline_rounded,
              label: 'Change Password',
              onTap: () => _showChangePassword(context, auth),
            ),
            _Tile(
              icon: Icons.devices_outlined,
              label: 'Sign out all devices',
              onTap: () async {
                final confirmed = await showDialog<bool>(
                  context: context,
                  builder: (dialogContext) => AlertDialog(
                    title: const Text('Sign out all devices?'),
                    content: const Text(
                      'This will revoke every active PlanNex session for your account.',
                    ),
                    actions: [
                      TextButton(
                        onPressed: () => Navigator.pop(dialogContext, false),
                        child: const Text('Cancel'),
                      ),
                      TextButton(
                        onPressed: () => Navigator.pop(dialogContext, true),
                        child: const Text('Sign out all'),
                      ),
                    ],
                  ),
                );
                if (confirmed != true || !context.mounted) return;
                await auth.logout(revokeAll: true);
                if (context.mounted) {
                  Navigator.pushNamedAndRemoveUntil(
                    context,
                    AppRoutes.login,
                    (route) => false,
                  );
                }
              },
            ),
            if (user?.pendingEmail != null)
              _Tile(
                icon: Icons.mark_email_unread_outlined,
                label: 'Verify ${user!.pendingEmail}',
                trailing: IconButton(
                  tooltip: 'Resend verification email',
                  icon: const Icon(Icons.refresh_rounded),
                  onPressed: () async {
                    final sent =
                        await auth.resendVerification(user.pendingEmail!);
                    if (!context.mounted) return;
                    ScaffoldMessenger.of(context).showSnackBar(
                      SnackBar(
                        content: Text(sent
                            ? 'If verification is still required, a link has been sent.'
                            : auth.errorMessage ??
                                'Unable to resend the email.'),
                      ),
                    );
                  },
                ),
                onTap: () async {
                  final sent =
                      await auth.resendVerification(user.pendingEmail!);
                  if (!context.mounted) return;
                  ScaffoldMessenger.of(context).showSnackBar(
                    SnackBar(
                      content: Text(sent
                          ? 'If verification is still required, a link has been sent.'
                          : auth.errorMessage ?? 'Unable to resend the email.'),
                    ),
                  );
                },
              ),
            const SizedBox(height: 16),

            _SectionLabel('Preferences'),
            _Tile(
              icon: themeProvider.isDarkMode
                  ? Icons.dark_mode_rounded
                  : Icons.brightness_6_outlined,
              label: 'Appearance',
              trailing: DropdownButtonHideUnderline(
                child: DropdownButton<ThemeMode>(
                  value: themeProvider.themeMode,
                  items: const [
                    DropdownMenuItem(
                      value: ThemeMode.system,
                      child: Text('System'),
                    ),
                    DropdownMenuItem(
                      value: ThemeMode.light,
                      child: Text('Light'),
                    ),
                    DropdownMenuItem(
                      value: ThemeMode.dark,
                      child: Text('Dark'),
                    ),
                  ],
                  onChanged: (mode) {
                    if (mode != null) themeProvider.setThemeMode(mode);
                  },
                ),
              ),
            ),
            const SizedBox(height: 16),

            _SectionLabel('About'),
            _Tile(
                icon: Icons.info_outline_rounded,
                label: 'App Version',
                trailing: Text('1.0.0', style: theme.textTheme.bodySmall)),
            const SizedBox(height: 24),

            // Logout
            SizedBox(
              width: double.infinity,
              child: OutlinedButton.icon(
                icon: const Icon(Icons.logout_rounded),
                label: const Text('Log Out',
                    style:
                        TextStyle(fontWeight: FontWeight.w700, fontSize: 15)),
                style: OutlinedButton.styleFrom(
                  foregroundColor: AppTheme.errorColor,
                  side: BorderSide(
                      color: AppTheme.errorColor.withValues(alpha: 0.5)),
                  minimumSize: const Size(double.infinity, 50),
                  shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(12)),
                ),
                onPressed: () async {
                  final confirm = await showDialog<bool>(
                    context: context,
                    builder: (_) => AlertDialog(
                      title: const Text('Log Out'),
                      content: const Text('Are you sure you want to log out?'),
                      actions: [
                        TextButton(
                            onPressed: () => Navigator.pop(context, false),
                            child: const Text('Cancel')),
                        TextButton(
                          onPressed: () => Navigator.pop(context, true),
                          style: TextButton.styleFrom(
                              foregroundColor: AppTheme.errorColor),
                          child: const Text('Log Out'),
                        ),
                      ],
                    ),
                  );
                  if (confirm == true && context.mounted) {
                    await context.read<AuthProvider>().logout();
                    if (context.mounted) {
                      Navigator.pushReplacementNamed(context, AppRoutes.login);
                    }
                  }
                },
              ),
            ),
            const SizedBox(height: 20),
          ],
        ),
      ),
    );
  }

  Future<void> _showAvatarActions(
    BuildContext context,
    AuthProvider auth,
  ) async {
    final action = await showModalBottomSheet<String>(
      context: context,
      builder: (context) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: const Icon(Icons.photo_library_outlined),
              title: const Text('Choose a profile picture'),
              onTap: () => Navigator.pop(context, 'choose'),
            ),
            if (auth.user?.profilePictureUrl != null)
              ListTile(
                leading: const Icon(Icons.delete_outline_rounded),
                title: const Text('Remove profile picture'),
                onTap: () => Navigator.pop(context, 'remove'),
              ),
          ],
        ),
      ),
    );

    if (!context.mounted) return;
    if (action == 'choose') {
      final selected = await ImagePicker().pickImage(
        source: ImageSource.gallery,
        imageQuality: 85,
      );
      if (selected == null) return;
      final bytes = await selected.readAsBytes();
      if (!context.mounted) return;
      if (bytes.length > 5 * 1024 * 1024) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Choose an image smaller than 5 MB.')),
        );
        return;
      }
      final uploaded = await auth.uploadProfilePicture(
        bytes: bytes,
        filename: selected.name,
      );
      if (!context.mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(uploaded
              ? 'Profile picture updated.'
              : auth.errorMessage ?? 'Unable to upload the image.'),
        ),
      );
    } else if (action == 'remove') {
      final removed = await auth.removeProfilePicture();
      if (!context.mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(removed
              ? 'Profile picture removed.'
              : auth.errorMessage ?? 'Unable to remove the image.'),
        ),
      );
    }
  }

  void _showEditProfile(BuildContext context, AuthProvider auth) {
    final nameCtrl = TextEditingController(text: auth.user?.fullName ?? '');
    final emailCtrl = TextEditingController(text: auth.user?.email ?? '');
    final departmentCtrl =
        TextEditingController(text: auth.user?.department ?? '');
    final passwordCtrl = TextEditingController();
    var emailChanged = false;
    var saving = false;
    String? validationError;
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setModalState) => Padding(
          padding: EdgeInsets.only(
              bottom: MediaQuery.of(ctx).viewInsets.bottom,
              left: 20,
              right: 20,
              top: 20),
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text('Edit Profile',
                    style:
                        TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
                const SizedBox(height: 16),
                TextField(
                    controller: nameCtrl,
                    decoration: const InputDecoration(labelText: 'Full Name')),
                const SizedBox(height: 12),
                TextField(
                    controller: departmentCtrl,
                    decoration: const InputDecoration(labelText: 'Department')),
                const SizedBox(height: 12),
                TextField(
                  controller: emailCtrl,
                  keyboardType: TextInputType.emailAddress,
                  decoration: const InputDecoration(labelText: 'Email'),
                  onChanged: (value) => setModalState(() {
                    emailChanged = value.trim() != auth.user?.email;
                    validationError = null;
                  }),
                ),
                if (emailChanged) ...[
                  const SizedBox(height: 12),
                  TextField(
                    controller: passwordCtrl,
                    obscureText: true,
                    decoration: const InputDecoration(
                      labelText: 'Current password',
                      helperText: 'Required to request an email change.',
                    ),
                  ),
                ],
                if (validationError != null || auth.errorMessage != null) ...[
                  const SizedBox(height: 8),
                  Text(
                    validationError ?? auth.errorMessage!,
                    style: TextStyle(color: AppTheme.errorColor),
                  ),
                ],
                const SizedBox(height: 20),
                SizedBox(
                  width: double.infinity,
                  child: ElevatedButton(
                    onPressed: saving
                        ? null
                        : () async {
                            if (emailChanged && passwordCtrl.text.isEmpty) {
                              setModalState(() => validationError =
                                  'Enter your current password to change email.');
                              return;
                            }
                            setModalState(() => saving = true);
                            final updated = await auth.updateProfile(
                              fullName: nameCtrl.text.trim(),
                              department: departmentCtrl.text.trim(),
                              email:
                                  emailChanged ? emailCtrl.text.trim() : null,
                              oldPassword:
                                  emailChanged ? passwordCtrl.text : null,
                            );
                            if (!ctx.mounted || !mounted) return;
                            if (updated) {
                              Navigator.pop(ctx);
                              ScaffoldMessenger.of(context).showSnackBar(
                                SnackBar(
                                  content: Text(emailChanged
                                      ? 'Profile updated. Verify the new email address to apply it.'
                                      : 'Profile updated.'),
                                ),
                              );
                            } else {
                              setModalState(() => saving = false);
                            }
                          },
                    child: Text(saving ? 'Saving...' : 'Save Changes'),
                  ),
                ),
                const SizedBox(height: 16),
              ],
            ),
          ),
        ),
      ),
    );
  }

  void _showChangePassword(BuildContext context, AuthProvider auth) {
    final oldCtrl = TextEditingController();
    final newCtrl = TextEditingController();
    final confirmCtrl = TextEditingController();
    var saving = false;
    String? validationError;
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setModalState) => Padding(
          padding: EdgeInsets.only(
              bottom: MediaQuery.of(ctx).viewInsets.bottom,
              left: 20,
              right: 20,
              top: 20),
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text('Change Password',
                    style:
                        TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
                const SizedBox(height: 16),
                TextField(
                    controller: oldCtrl,
                    obscureText: true,
                    decoration:
                        const InputDecoration(labelText: 'Current Password')),
                const SizedBox(height: 12),
                TextField(
                    controller: newCtrl,
                    obscureText: true,
                    decoration: const InputDecoration(
                        labelText: 'New Password',
                        helperText:
                            '8-128 characters, with a letter and a number')),
                const SizedBox(height: 12),
                TextField(
                    controller: confirmCtrl,
                    obscureText: true,
                    decoration:
                        const InputDecoration(labelText: 'Confirm Password')),
                if (validationError != null || auth.errorMessage != null) ...[
                  const SizedBox(height: 8),
                  Text(validationError ?? auth.errorMessage!,
                      style: TextStyle(color: AppTheme.errorColor)),
                ],
                const SizedBox(height: 20),
                SizedBox(
                  width: double.infinity,
                  child: ElevatedButton(
                    onPressed: saving
                        ? null
                        : () async {
                            final password = newCtrl.text;
                            if (oldCtrl.text.isEmpty) {
                              setModalState(() => validationError =
                                  'Enter your current password.');
                              return;
                            }
                            if (password.length < 8 ||
                                password.length > 128 ||
                                !RegExp(r'[A-Za-z]').hasMatch(password) ||
                                !RegExp(r'[0-9]').hasMatch(password)) {
                              setModalState(() => validationError =
                                  'Use 8-128 characters with at least one letter and number.');
                              return;
                            }
                            if (password != confirmCtrl.text) {
                              setModalState(() =>
                                  validationError = 'Passwords do not match.');
                              return;
                            }
                            setModalState(() => saving = true);
                            final updated = await auth.changePassword(
                              oldPassword: oldCtrl.text,
                              newPassword: password,
                            );
                            if (!ctx.mounted || !mounted) return;
                            if (updated) {
                              Navigator.pop(ctx);
                              Navigator.pushNamedAndRemoveUntil(
                                context,
                                AppRoutes.login,
                                (route) => false,
                              );
                            } else {
                              setModalState(() => saving = false);
                            }
                          },
                    child: Text(saving ? 'Updating...' : 'Update Password'),
                  ),
                ),
                const SizedBox(height: 16),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _WhiteStat extends StatelessWidget {
  final String value, label;
  const _WhiteStat(this.value, this.label);
  @override
  Widget build(BuildContext context) => Column(children: [
        Text(value,
            style: const TextStyle(
                color: Colors.white,
                fontSize: 22,
                fontWeight: FontWeight.w800)),
        Text(label,
            style: TextStyle(
                color: Colors.white.withValues(alpha: 0.7), fontSize: 12)),
      ]);
}

class _SectionLabel extends StatelessWidget {
  final String label;
  const _SectionLabel(this.label);
  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: Text(label,
            style: Theme.of(context).textTheme.labelSmall?.copyWith(
                  letterSpacing: 1,
                  fontWeight: FontWeight.w700,
                )),
      );
}

class _Tile extends StatelessWidget {
  final IconData icon;
  final String label;
  final Widget? trailing;
  final VoidCallback? onTap;
  const _Tile(
      {required this.icon, required this.label, this.trailing, this.onTap});

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    return Container(
      margin: const EdgeInsets.only(bottom: 2),
      decoration: BoxDecoration(
        color: isDark ? const Color(0xFF1E293B) : Colors.white,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: Theme.of(context).dividerColor),
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(12),
        child: Material(
          color: Colors.transparent,
          child: ListTile(
            leading: Icon(icon, color: AppTheme.primaryColor, size: 22),
            title: Text(label,
                style:
                    const TextStyle(fontWeight: FontWeight.w600, fontSize: 14)),
            trailing:
                trailing ?? const Icon(Icons.chevron_right_rounded, size: 18),
            onTap: onTap,
            contentPadding:
                const EdgeInsets.symmetric(horizontal: 16, vertical: 2),
          ),
        ),
      ),
    );
  }
}
