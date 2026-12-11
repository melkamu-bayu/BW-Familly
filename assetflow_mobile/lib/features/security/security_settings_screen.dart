import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../../core/theme.dart';
import '../../data/api.dart';
import '../../state/auth_provider.dart';
import '../../ui/kit.dart';

/// The user's account security settings (shared with the admin web).
final securitySettingsProvider = FutureProvider.autoDispose<Map<String, dynamic>>(
    (ref) async => (await Api.get('/auth/me/security')) as Map<String, dynamic>);

String _minutes(int m) => '$m minute${m == 1 ? '' : 's'}';

/// Account security: Automatic Logout After Inactivity (admin web: My Account >
/// Security & Active Sessions). Saved to the account, so web and app share it.
class SecuritySettingsScreen extends ConsumerStatefulWidget {
  const SecuritySettingsScreen({super.key});
  @override
  ConsumerState<SecuritySettingsScreen> createState() => _SecuritySettingsScreenState();
}

class _SecuritySettingsScreenState extends ConsumerState<SecuritySettingsScreen> {
  int? _choice;
  bool _saving = false;
  String? _error;

  Future<void> _save(int minutes) async {
    if (_saving) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final r = await Api.put('/auth/me/security', {'idle_timeout_minutes': minutes}) as Map;
      final saved = (r['idle_timeout_minutes'] as num).toInt();
      await ref.read(authProvider.notifier).updateIdleMinutes(saved);
      ref.invalidate(securitySettingsProvider);
      if (mounted) {
        setState(() => _choice = null);
        showSnack(context, 'Saved: you will be logged out after ${_minutes(saved)} of inactivity');
      }
    } catch (e) {
      if (mounted) setState(() => _error = describeApiError(e));
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final settings = ref.watch(securitySettingsProvider);
    return PageScaffold(
      title: 'Security',
      showBack: true,
      onRefresh: () async => ref.invalidate(securitySettingsProvider),
      children: [
        AsyncBlock<Map<String, dynamic>>(
          value: settings,
          onRetry: () => ref.invalidate(securitySettingsProvider),
          builder: (s) {
            final current = (s['idle_timeout_minutes'] as num).toInt();
            final isDefault = s['is_default'] == true;
            final def = (s['default'] as num?)?.toInt() ?? 15;
            final options = {...((s['options'] as List?) ?? const [1, 2, 3, 5, 10, 15]).map((e) => (e as num).toInt()), current}.toList()..sort();
            final selected = _choice ?? current;
            return SectionCard(
              title: 'Automatic Logout After Inactivity',
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                const Text('Automatically sign out when your account has been inactive for the selected period. Applies to all your devices, web and mobile.',
                    style: TextStyle(color: AppTheme.text2, height: 1.35)),
                const Gap(12),
                Text.rich(
                  key: const ValueKey('idle-current'),
                  TextSpan(children: [
                    const TextSpan(text: 'Current setting: '),
                    TextSpan(text: _minutes(current), style: const TextStyle(fontWeight: FontWeight.w700)),
                    if (isDefault) const TextSpan(text: ' (default)'),
                  ]),
                ),
                const Gap(8),
                const Text('Log out after inactivity', style: TextStyle(fontWeight: FontWeight.w600)),
                const Gap(6),
                Wrap(spacing: 8, runSpacing: 8, children: [
                  for (final m in options)
                    ChoiceChip(
                      key: ValueKey('idle-$m'),
                      label: Text('${_minutes(m)}${m == def ? ' (default)' : ''}'),
                      selected: selected == m,
                      onSelected: _saving ? null : (_) => setState(() => _choice = m),
                    ),
                ]),
                const Gap(14),
                FormErrorBanner(_error),
                SubmitButton(label: 'Save', busy: _saving, onPressed: selected == current ? null : () => _save(selected)),
                const Gap(6),
                Text('Maximum ${(s['max'] as num?)?.toInt() ?? 15} minutes. A warning appears shortly before you are signed out.',
                    style: const TextStyle(color: AppTheme.text2, fontSize: 12)),
              ]),
            );
          },
        ),
      ],
    );
  }
}
