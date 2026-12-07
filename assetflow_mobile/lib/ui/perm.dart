import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../state/auth_provider.dart';

/// UI-only permission check (the API enforces every rule). Uses the
/// `resource:action` list from /auth/me; `*` means super_admin.
extension PermRef on WidgetRef {
  bool can(String resource, String action) => watch(authProvider).user?.can(resource, action) ?? false;
}
