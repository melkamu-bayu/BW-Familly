import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api_client.dart';
import '../../core/config.dart';
import '../../core/theme.dart';
import '../../core/validation/validators.dart';
import '../../data/providers.dart';
import '../../screens/settings/change_password_dialog.dart';
import '../../state/auth_provider.dart';
import '../../state/lock_provider.dart';
import '../../ui/kit.dart';
import '../../ui/perm.dart';
import '../../widgets/sync_status_tile.dart';

/// "More" tab: profile, business shortcuts, admin tools the role allows,
/// device security (PIN, biometrics, lock), offline sync and sign out.
/// User/role management and backups stay in the admin web by design.
class MoreScreen extends ConsumerWidget {
  const MoreScreen({super.key});

  Widget _header(String text) => Padding(
        padding: const EdgeInsets.fromLTRB(4, 14, 4, 6),
        child: Text(text, style: const TextStyle(fontSize: 12, color: AppTheme.text2, fontWeight: FontWeight.w700, letterSpacing: 0.6)),
      );

  Widget _link(BuildContext context, IconData icon, String title, String route, {String? subtitle, Widget? trailing}) => ListTile(
        leading: Icon(icon, color: AppTheme.blue),
        title: Text(title),
        subtitle: subtitle == null ? null : Text(subtitle),
        trailing: trailing ?? const Icon(Icons.chevron_right),
        onTap: () => context.push(route),
      );

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final user = ref.watch(authProvider).user;
    final unread = ref.watch(unreadCountProvider).valueOrNull ?? 0;
    return PageScaffold(
      title: 'More',
      children: [
        if (user != null)
          Card(
            child: ListTile(
              contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
              leading: CircleAvatar(
                radius: 24,
                backgroundColor: AppTheme.navy,
                child: Text(user.fullName.isNotEmpty ? user.fullName[0].toUpperCase() : '?', style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700)),
              ),
              title: Text(user.fullName, style: const TextStyle(fontWeight: FontWeight.w700)),
              subtitle: Text(user.email),
              trailing: StatusPill(user.role.replaceAll('_', ' ')),
            ),
          ),
        _header('BUSINESS'),
        Card(
          child: Column(children: [
            if (ref.can('intelligence', 'read'))
              _link(context, Icons.auto_graph, 'BW AI Business Intelligence', '/intelligence', subtitle: 'Health, forecasts, risks, advisor, growth plan'),
            if (ref.can('accounts', 'read')) _link(context, Icons.account_balance_wallet_outlined, 'Cash & bank accounts', '/accounts'),
            _link(
              context,
              Icons.notifications_outlined,
              'Notifications',
              '/notifications',
              trailing: unread > 0
                  ? Badge(label: Text('$unread'), child: const Icon(Icons.chevron_right))
                  : const Icon(Icons.chevron_right),
            ),
            if (ref.can('audit', 'read')) _link(context, Icons.history, 'Audit trail', '/audit', subtitle: 'Who changed what, and when'),
          ]),
        ),
        _header('SECURITY'),
        Card(
          child: Column(children: [
            const SyncStatusTile(),
            ListTile(
              leading: const Icon(Icons.timer_outlined, color: AppTheme.blue),
              title: const Text('Automatic logout'),
              subtitle: Text('After ${user?.idleTimeoutMinutes ?? 15} minute${(user?.idleTimeoutMinutes ?? 15) == 1 ? '' : 's'} of inactivity'),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => context.push('/security'),
            ),
            ListTile(
              leading: const Icon(Icons.password_outlined, color: AppTheme.blue),
              title: const Text('Change password'),
              subtitle: const Text('Signs you out on your other devices'),
              onTap: () => showChangePasswordDialog(context, ref),
            ),
            ListTile(
              leading: const Icon(Icons.pin_outlined, color: AppTheme.blue),
              title: const Text('App PIN'),
              subtitle: Text(user?.pinIsSet == true ? 'PIN is set — tap to change it' : 'Set a PIN to unlock the app quickly'),
              onTap: () => _setPin(context, ref),
            ),
            SwitchListTile(
              secondary: const Icon(Icons.fingerprint, color: AppTheme.blue),
              title: const Text('Biometric unlock'),
              value: user?.biometricEnabled ?? false,
              onChanged: (enabled) => _toggleBiometric(context, ref, enabled),
            ),
            if (user?.pinIsSet == true || user?.biometricEnabled == true)
              ListTile(
                leading: const Icon(Icons.lock_outline, color: AppTheme.blue),
                title: const Text('Lock now'),
                onTap: () => ref.read(lockProvider.notifier).lock(),
              ),
          ]),
        ),
        const Gap(12),
        Card(
          child: ListTile(
            leading: const Icon(Icons.logout, color: AppTheme.danger),
            title: const Text('Sign out', style: TextStyle(color: AppTheme.danger, fontWeight: FontWeight.w600)),
            onTap: () async {
              final ok = await confirmAction(context, title: 'Sign out?', message: 'You will need your password to sign in again.', confirmLabel: 'Sign out', danger: true);
              if (ok) await ref.read(authProvider.notifier).logout();
            },
          ),
        ),
        const Gap(16),
        const Center(
          child: Text('${AppConfig.appName} · v${AppConfig.appVersion}',
              style: TextStyle(color: AppTheme.text2, fontSize: 12)),
        ),
        const Center(
          child: Padding(
            padding: EdgeInsets.only(top: 4),
            child: Text('Users, roles and backups are managed in the admin web.', style: TextStyle(color: AppTheme.text2, fontSize: 12)),
          ),
        ),
      ],
    );
  }

  Future<void> _setPin(BuildContext context, WidgetRef ref) async {
    final pin = TextEditingController();
    await showDialog<void>(
      context: context,
      builder: (dialogContext) {
        String? error;
        var busy = false;
        return StatefulBuilder(
          builder: (dialogContext, setState) => AlertDialog(
            title: const Text('Set app PIN'),
            content: TextField(
              controller: pin,
              keyboardType: TextInputType.number,
              obscureText: true,
              maxLength: 8,
              decoration: InputDecoration(labelText: '4–8 digit PIN', errorText: error),
            ),
            actions: [
              TextButton(onPressed: () => Navigator.pop(dialogContext), child: const Text('Cancel')),
              FilledButton(
                onPressed: busy
                    ? null
                    : () async {
                        final problem = Validators.pin(pin.text);
                        if (problem != null) return setState(() => error = problem);
                        setState(() => busy = true);
                        try {
                          await ApiClient.instance.dio.post('/auth/pin/set', data: {'pin': pin.text});
                          await ref.read(authProvider.notifier).refreshUser();
                          if (dialogContext.mounted) Navigator.pop(dialogContext);
                          if (context.mounted) showSnack(context, 'PIN set');
                        } catch (e) {
                          setState(() {
                            busy = false;
                            error = describeApiError(e);
                          });
                        }
                      },
                child: const Text('Save'),
              ),
            ],
          ),
        );
      },
    );
  }

  Future<void> _toggleBiometric(BuildContext context, WidgetRef ref, bool enabled) async {
    try {
      await ApiClient.instance.dio.post('/auth/biometric', data: {'enabled': enabled});
      await ref.read(authProvider.notifier).refreshUser();
      if (context.mounted) showSnack(context, enabled ? 'Biometric unlock enabled' : 'Biometric unlock disabled');
    } catch (e) {
      if (context.mounted) showSnack(context, describeApiError(e), error: true);
    }
  }
}
