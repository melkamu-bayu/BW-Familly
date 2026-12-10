import 'dart:async';

import 'package:clock/clock.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/api_client.dart';
import '../core/config.dart';
import '../core/theme.dart';
import '../screens/auth/app_lock_screen.dart';
import '../state/auth_provider.dart';
import '../state/lock_provider.dart';

/// Wraps the whole app below MaterialApp.router and enforces two rules:
///
/// * **Lock** (Section 20): after [AppConfig.idleLockTimeout] in the
///   background the app asks for the PIN/biometric again.
/// * **Idle sign-out**: after the server's idle limit (default 15 minutes)
///   without a touch, the user is signed out (the session ends on the server
///   too), with a one-minute warning while the app is open. Time spent in the
///   background counts. The server enforces the same limit independently.
///
/// Both are overlays in a Stack rather than routes, so they work whatever
/// screen go_router is showing.
class IdleLockGate extends ConsumerStatefulWidget {
  final Widget child;
  const IdleLockGate({super.key, required this.child});

  /// How often activity is reported to the server while the user is active.
  static const heartbeatInterval = Duration(seconds: 60);
  static const warning = Duration(seconds: 60);

  @override
  ConsumerState<IdleLockGate> createState() => _IdleLockGateState();
}

class _IdleLockGateState extends ConsumerState<IdleLockGate> with WidgetsBindingObserver {
  DateTime? _backgroundedAt;
  DateTime _lastActivity = clock.now();
  DateTime _lastHeartbeat = clock.now();
  Timer? _ticker;
  int? _secondsLeft;   // non-null while the warning is shown
  bool _signingOut = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _ticker = Timer.periodic(const Duration(seconds: 1), (_) => _tick());
  }

  @override
  void dispose() {
    _ticker?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  Duration? get _limit {
    final auth = ref.read(authProvider);
    final minutes = auth.user?.idleTimeoutMinutes ?? 0;
    if (auth.status != AuthStatus.authenticated || minutes <= 0) return null;
    return Duration(minutes: minutes);
  }

  void _onActivity() {
    if (_secondsLeft != null) return;   // once warned, only "Stay signed in" keeps the session
    _lastActivity = clock.now();
    if (_limit != null && clock.now().difference(_lastHeartbeat) >= IdleLockGate.heartbeatInterval) _heartbeat();
  }

  void _heartbeat() {
    _lastHeartbeat = clock.now();
    // Offline or failing: the local timer still applies.
    ApiClient.instance.dio.post('/auth/activity').then((_) {}, onError: (_) {});
  }

  void _stay() {
    _lastActivity = clock.now();
    setState(() => _secondsLeft = null);
    _heartbeat();
  }

  Future<void> _signOut() async {
    if (_signingOut) return;
    _signingOut = true;
    setState(() => _secondsLeft = null);
    ref.read(lockProvider.notifier).unlock();
    await ref.read(authProvider.notifier).logout(idle: true);
    _signingOut = false;
  }

  void _tick() {
    final limit = _limit;
    if (limit == null) {
      if (_secondsLeft != null) setState(() => _secondsLeft = null);
      _lastActivity = clock.now();   // the clock starts when the user signs in
      return;
    }
    final idle = clock.now().difference(_lastActivity);
    if (idle >= limit) {
      _signOut();
    } else if (idle >= limit - IdleLockGate.warning) {
      final left = (limit - idle).inSeconds.clamp(1, IdleLockGate.warning.inSeconds);
      if (left != _secondsLeft) setState(() => _secondsLeft = left);
    } else if (_secondsLeft != null) {
      setState(() => _secondsLeft = null);
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final isAuthenticated = ref.read(authProvider).status == AuthStatus.authenticated;
    if (!isAuthenticated) return; // nothing to lock before login

    if (state == AppLifecycleState.paused || state == AppLifecycleState.inactive) {
      _backgroundedAt ??= clock.now();
    } else if (state == AppLifecycleState.resumed) {
      final backgroundedAt = _backgroundedAt;
      _backgroundedAt = null;
      _tick();   // idle limit first: time in the background counts
      if (_signingOut) return;
      if (backgroundedAt != null &&
          clock.now().difference(backgroundedAt) >= AppConfig.idleLockTimeout) {
        ref.read(lockProvider.notifier).lock();
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final isLocked = ref.watch(lockProvider);
    final left = _secondsLeft;

    return Listener(
      behavior: HitTestBehavior.translucent,
      onPointerDown: (_) => _onActivity(),
      onPointerMove: (_) => _onActivity(),
      onPointerSignal: (_) => _onActivity(),
      child: Stack(
        children: [
          widget.child,
          if (isLocked)
            AppLockScreen(onUnlocked: () => ref.read(lockProvider.notifier).unlock()),
          if (left != null) _IdleWarning(secondsLeft: left, onStay: _stay, onSignOut: _signOut),
        ],
      ),
    );
  }
}

class _IdleWarning extends StatelessWidget {
  final int secondsLeft;
  final VoidCallback onStay;
  final VoidCallback onSignOut;
  const _IdleWarning({required this.secondsLeft, required this.onStay, required this.onSignOut});

  @override
  Widget build(BuildContext context) {
    return Positioned.fill(
      child: Material(
        color: Colors.black54,
        child: SafeArea(
          child: Center(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 420),
                child: Card(
                  child: Padding(
                    padding: const EdgeInsets.all(20),
                    child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                      const Text('Are you still there?', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800, color: AppTheme.ink)),
                      const SizedBox(height: 10),
                      Text(
                        'For your security you will be signed out in $secondsLeft second${secondsLeft == 1 ? '' : 's'} because there has been no activity.',
                        style: const TextStyle(color: AppTheme.text2, height: 1.35),
                      ),
                      const SizedBox(height: 18),
                      FilledButton(onPressed: onStay, child: const Text('Stay signed in')),
                      const SizedBox(height: 8),
                      TextButton(onPressed: onSignOut, child: const Text('Sign out now')),
                    ]),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
