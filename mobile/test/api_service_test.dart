import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:task_manager_mobile/services/api_service.dart';

void main() {
  test('concurrent authenticated GET requests share one token refresh',
      () async {
    var failedRequests = 0;
    var refreshCalls = 0;
    final bothInitialRequests = Completer<void>();
    final client = _TestClient((request) async {
      if (request.headers['authorization'] == 'Bearer expired') {
        failedRequests++;
        if (failedRequests == 2) bothInitialRequests.complete();
        await bothInitialRequests.future;
        return _response(401);
      }
      return _response(200, '{"ok":true}');
    });
    final api = ApiService(client: client)..setToken('expired');
    api.setRefreshAccessTokenCallback(() async {
      refreshCalls++;
      await Future<void>.delayed(Duration.zero);
      api.setToken('fresh');
      return 'fresh';
    });

    final results = await Future.wait([
      api.get('/first'),
      api.get('/second'),
    ]);

    expect(results, [
      {'ok': true},
      {'ok': true}
    ]);
    expect(refreshCalls, 1);
    expect(client.requestCount, 4);
  });

  test('POST mutations are not automatically retried after 401', () async {
    var refreshCalls = 0;
    final client = _TestClient((_) async => _response(401));
    final api = ApiService(client: client)..setToken('expired');
    api.setRefreshAccessTokenCallback(() async {
      refreshCalls++;
      return 'fresh';
    });

    await expectLater(
        api.post('/write', {'change': true}), throwsA(isA<ApiException>()));

    expect(refreshCalls, 0);
    expect(client.requestCount, 1);
  });
}

http.StreamedResponse _response(int statusCode, [String body = '{}']) =>
    http.StreamedResponse(Stream.value(utf8.encode(body)), statusCode);

class _TestClient extends http.BaseClient {
  _TestClient(this._handler);

  final Future<http.StreamedResponse> Function(http.BaseRequest) _handler;
  int requestCount = 0;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) {
    requestCount++;
    return _handler(request);
  }
}
