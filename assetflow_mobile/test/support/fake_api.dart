import 'dart:convert';
import 'dart:typed_data';

import 'package:assetflow_mobile/core/api_client.dart';
import 'package:assetflow_mobile/models/models.dart';
import 'package:assetflow_mobile/state/auth_provider.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

/// One recorded request made by the app under test.
class Hit {
  final String method, path;
  final Map<String, dynamic> query;
  final Object? body;
  Hit(this.method, this.path, this.query, this.body);
  @override
  String toString() => '$method $path $query';
}

/// In-memory stand-in for the backend: answers by "METHOD /path" (path
/// relative to /api/v1, without query). Unknown routes return 404 so a test
/// fails loudly instead of silently rendering nothing.
class FakeApi implements HttpClientAdapter {
  final Map<String, Object? Function(Hit)> routes = {};
  final List<Hit> hits = [];

  void on(String route, Object? body, {int status = 200}) => routes[route] = (_) => status == 200 ? body : _Status(status, body);
  void onFn(String route, Object? Function(Hit) fn) => routes[route] = fn;

  @override
  Future<ResponseBody> fetch(RequestOptions options, Stream<Uint8List>? requestStream, Future<void>? cancelFuture) async {
    final path = options.uri.path.replaceFirst(RegExp(r'^.*?/api/v1'), '');
    Object? body;
    if (requestStream != null) {
      final bytes = await requestStream.fold<List<int>>(<int>[], (a, b) => a..addAll(b));
      if (bytes.isNotEmpty) body = jsonDecode(utf8.decode(bytes));
    }
    final hit = Hit(options.method, path, Map<String, dynamic>.from(options.uri.queryParameters), body ?? options.data);
    hits.add(hit);
    final handler = routes['${options.method} $path'];
    var status = 200;
    Object? out = {'detail': 'No fake route for ${options.method} $path'};
    if (handler == null) {
      status = 404;
    } else {
      out = handler(hit);
      if (out is _Status) {
        status = out.code;
        out = out.body;
      }
    }
    return ResponseBody.fromString(jsonEncode(out), status, headers: {
      Headers.contentTypeHeader: [Headers.jsonContentType],
    });
  }

  Iterable<Hit> calls(String method, String path) => hits.where((h) => h.method == method && h.path == path);

  @override
  void close({bool force = false}) {}
}

class _Status {
  final int code;
  final Object? body;
  _Status(this.code, this.body);
}

/// Return from an [FakeApi.onFn] handler to answer with a status code.
Object fakeStatus(int code, Object? body) => _Status(code, body);

CurrentUser testUser({List<String> permissions = const ['*'], String role = 'super_admin', String fullName = 'Test Owner', int idleTimeoutMinutes = 0}) => CurrentUser(
      id: '00000000-0000-0000-0000-000000000001',
      email: 'owner@example.com',
      fullName: fullName,
      role: role,
      permissions: permissions,
      idleTimeoutMinutes: idleTimeoutMinutes,
    );

/// Installs [api] on the shared client and pumps [screen] as a signed-in
/// user on a typical phone viewport.
Future<void> pumpScreen(WidgetTester tester, Widget screen, FakeApi api, {CurrentUser? user}) async {
  FlutterSecureStorage.setMockInitialValues({});
  ApiClient.instance.dio.httpClientAdapter = api;
  tester.view.physicalSize = const Size(1080, 2400);
  tester.view.devicePixelRatio = 2.75;
  addTearDown(tester.view.reset);
  final u = user ?? testUser();
  await tester.pumpWidget(ProviderScope(
    overrides: [authProvider.overrideWith((ref) => AuthNotifier.withState(AuthState.authenticated(u)))],
    child: MaterialApp(home: screen),
  ));
  await settle(tester);
}

/// Lets fake responses resolve without waiting on endless spinners.
Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 8; i++) {
    await tester.pump(const Duration(milliseconds: 50));
  }
}
