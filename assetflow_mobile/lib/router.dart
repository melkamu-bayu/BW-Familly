import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'app/home_shell.dart';
import 'data/entities.dart';
import 'features/accounts/accounts_screen.dart';
import 'features/assets/assets_screen.dart';
import 'features/audit/audit_screen.dart';
import 'features/dashboard/dashboard_screen.dart';
import 'features/intelligence/intelligence_screen.dart';
import 'features/more/more_screen.dart';
import 'features/notifications/notifications_screen.dart';
import 'features/properties/properties_screen.dart';
import 'features/properties/property_detail_screen.dart';
import 'features/reports/reports_screen.dart';
import 'features/shop/shop_screen.dart';
import 'features/transactions/transactions_screen.dart';
import 'features/vehicles/vehicle_detail_screen.dart';
import 'features/security/security_settings_screen.dart';
import 'features/ventures/venture_detail_screen.dart';
import 'features/ventures/ventures_screen.dart';
import 'features/vehicles/vehicles_screen.dart';
import 'screens/auth/login_screen.dart';
import 'state/auth_provider.dart';

final rootNavigatorKey = GlobalKey<NavigatorState>();

/// Five tabs (each keeps its own scroll/navigation state) plus full-screen
/// module pages pushed above the tab bar so Android back pops one level.
final routerProvider = Provider<GoRouter>((ref) {
  return GoRouter(
    navigatorKey: rootNavigatorKey,
    initialLocation: '/splash',
    refreshListenable: _AuthListenable(ref),
    redirect: (context, state) {
      final status = ref.read(authProvider).status;
      final loc = state.matchedLocation;
      if (status == AuthStatus.unknown) return loc == '/splash' ? null : '/splash';
      if (status == AuthStatus.unauthenticated) return loc == '/login' ? null : '/login';
      if (loc == '/login' || loc == '/splash') return '/dashboard';
      return null;
    },
    routes: [
      GoRoute(path: '/splash', builder: (_, __) => const _Splash()),
      GoRoute(path: '/login', builder: (_, __) => const LoginScreen()),
      StatefulShellRoute.indexedStack(
        builder: (context, state, shell) => HomeShell(shell: shell),
        branches: [
          StatefulShellBranch(routes: [GoRoute(path: '/dashboard', builder: (_, __) => const DashboardScreen())]),
          StatefulShellBranch(routes: [GoRoute(path: '/money', builder: (_, __) => const TransactionsScreen())]),
          StatefulShellBranch(routes: [GoRoute(path: '/assets', builder: (_, __) => const AssetsScreen())]),
          StatefulShellBranch(routes: [GoRoute(path: '/reports', builder: (_, __) => const ReportsScreen())]),
          StatefulShellBranch(routes: [GoRoute(path: '/more', builder: (_, __) => const MoreScreen())]),
        ],
      ),
      GoRoute(path: '/vehicles', builder: (_, __) => const VehiclesScreen()),
      GoRoute(
        path: '/vehicles/:id',
        builder: (_, s) => VehicleDetailScreen(vehicleId: s.pathParameters['id']!, initial: s.extra is Vehicle ? s.extra as Vehicle : null),
      ),
      GoRoute(path: '/properties', builder: (_, __) => const PropertiesScreen()),
      GoRoute(
        path: '/properties/:id',
        builder: (_, s) => PropertyDetailScreen(propertyId: s.pathParameters['id']!, initial: s.extra is Property ? s.extra as Property : null),
      ),
      GoRoute(path: '/shop', builder: (_, __) => const ShopScreen()),
      // the gold-mining project ledger is retired; old links open Business Ventures
      GoRoute(path: '/project', redirect: (_, __) => '/ventures'),
      GoRoute(path: '/security', builder: (_, __) => const SecuritySettingsScreen()),
      GoRoute(path: '/ventures', builder: (_, __) => const VenturesScreen()),
      GoRoute(path: '/ventures/types', builder: (_, __) => const VentureTypesScreen()),
      GoRoute(path: '/ventures/:id', builder: (_, s) => VentureDetailScreen(ventureId: s.pathParameters['id']!)),
      GoRoute(path: '/accounts', builder: (_, __) => const AccountsScreen()),
      GoRoute(path: '/notifications', builder: (_, __) => const NotificationsScreen()),
      GoRoute(path: '/audit', builder: (_, __) => const AuditScreen()),
      GoRoute(path: '/intelligence', builder: (_, __) => const IntelligenceScreen()),
    ],
  );
});

class _Splash extends StatelessWidget {
  const _Splash();
  @override
  Widget build(BuildContext context) => const Scaffold(body: Center(child: CircularProgressIndicator()));
}

/// Bridges authProvider changes into GoRouter's refreshListenable so a
/// login/logout immediately re-runs the redirect.
class _AuthListenable extends ChangeNotifier {
  _AuthListenable(Ref ref) {
    ref.listen(authProvider, (_, __) => notifyListeners());
  }
}
