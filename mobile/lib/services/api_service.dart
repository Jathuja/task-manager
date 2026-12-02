import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import 'package:http/http.dart' as http;
import '../core/constants/app_constants.dart';

class ApiException implements Exception {
  final String message;
  final int? statusCode;
  const ApiException(this.message, {this.statusCode});
  @override
  String toString() => message;
}

class ApiService {
  ApiService({http.Client? client}) : _client = client ?? http.Client();
  static final ApiService instance = ApiService();

  final http.Client _client;

  String? _token;
  Future<String?> Function()? _refreshAccessToken;
  Future<String?>? _refreshInFlight;

  void setToken(String? token) => _token = token;

  void setRefreshAccessTokenCallback(Future<String?> Function()? callback) {
    _refreshAccessToken = callback;
  }

  Map<String, String> _authHeaders([String? token]) => {
        'Content-Type': 'application/json',
        if ((token ?? _token) != null)
          'Authorization': 'Bearer ${token ?? _token}',
      };

  Uri _uri(String path, {Map<String, String>? params}) {
    final base = Uri.parse(AppConstants.baseUrl + path);
    return params != null ? base.replace(queryParameters: params) : base;
  }

  Future<dynamic> get(String path, {Map<String, String>? params}) async {
    try {
      final requestToken = _token;
      final res = await _client
          .get(_uri(path, params: params), headers: _authHeaders(requestToken))
          .timeout(AppConstants.requestTimeout);
      if (res.statusCode == 401 &&
          await _refreshAfterUnauthorized(requestToken)) {
        final retry = await _client
            .get(_uri(path, params: params), headers: _authHeaders())
            .timeout(AppConstants.requestTimeout);
        return _handle(retry);
      }
      return _handle(res);
    } on SocketException {
      throw const ApiException(
          'No internet connection. Please check your network.');
    } on HttpException {
      throw const ApiException('Could not reach the server. Please try again.');
    }
  }

  Future<bool> _refreshAfterUnauthorized(String? requestToken) async {
    if (_token != requestToken) return _token != null;
    final refresh = _refreshAccessToken;
    if (refresh == null) return false;

    final inFlight = _refreshInFlight;
    if (inFlight != null) return await inFlight != null;

    late final Future<String?> sharedRefresh;
    sharedRefresh = Future<String?>.sync(refresh).whenComplete(() {
      if (identical(_refreshInFlight, sharedRefresh)) _refreshInFlight = null;
    });
    _refreshInFlight = sharedRefresh;
    return await sharedRefresh != null;
  }

  Future<dynamic> post(String path, Map<String, dynamic> body) async {
    try {
      final res = await _client
          .post(_uri(path), headers: _authHeaders(), body: jsonEncode(body))
          .timeout(AppConstants.requestTimeout);
      return _handle(res);
    } on SocketException {
      throw const ApiException(
          'No internet connection. Please check your network.');
    }
  }

  Future<dynamic> postFile(
    String path, {
    required Uint8List bytes,
    required String filename,
  }) async {
    try {
      final request = http.MultipartRequest('POST', _uri(path));
      if (_token != null) request.headers['Authorization'] = 'Bearer $_token';
      request.files.add(
        http.MultipartFile.fromBytes('file', bytes, filename: filename),
      );
      final streamed =
          await _client.send(request).timeout(AppConstants.requestTimeout);
      final response = await http.Response.fromStream(streamed);
      return _handle(response);
    } on SocketException {
      throw const ApiException(
          'No internet connection. Please check your network.');
    } on HttpException {
      throw const ApiException('Could not reach the server. Please try again.');
    }
  }

  Future<dynamic> postForm(String path, Map<String, String> fields) async {
    try {
      final res = await _client
          .post(
            _uri(path),
            headers: {
              'Content-Type': 'application/x-www-form-urlencoded',
              if (_token != null) 'Authorization': 'Bearer $_token',
            },
            body: fields,
          )
          .timeout(AppConstants.requestTimeout);
      return _handle(res);
    } on SocketException {
      throw const ApiException(
          'No internet connection. Please check your network.');
    }
  }

  Future<dynamic> put(String path, Map<String, dynamic> body) async {
    try {
      final res = await _client
          .put(_uri(path), headers: _authHeaders(), body: jsonEncode(body))
          .timeout(AppConstants.requestTimeout);
      return _handle(res);
    } on SocketException {
      throw const ApiException(
          'No internet connection. Please check your network.');
    }
  }

  Future<dynamic> delete(String path) async {
    try {
      final res = await _client
          .delete(_uri(path), headers: _authHeaders())
          .timeout(AppConstants.requestTimeout);
      return _handle(res);
    } on SocketException {
      throw const ApiException(
          'No internet connection. Please check your network.');
    }
  }

  dynamic _handle(http.Response res) {
    final body = res.body.isEmpty ? '{}' : res.body;
    final decoded = jsonDecode(body);
    if (res.statusCode >= 200 && res.statusCode < 300) return decoded;

    final msg = decoded is Map
        ? decoded['detail'] ?? 'Something went wrong.'
        : 'Something went wrong.';
    if (res.statusCode == 401) {
      throw ApiException('Session expired. Please log in again.',
          statusCode: 401);
    }
    throw ApiException(msg.toString(), statusCode: res.statusCode);
  }
}
