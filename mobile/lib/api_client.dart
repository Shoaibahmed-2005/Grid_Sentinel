import 'dart:convert';
import 'package:hive_flutter/hive_flutter.dart';
import 'package:http/http.dart' as http;

class GridSentinelApi {
  final String baseUrl;
  String? jwtToken;

  GridSentinelApi({this.baseUrl = "http://10.0.2.2:8000"});

  Future<Map<String, dynamic>> login(String username, String password) async {
    final res = await http.post(
      Uri.parse("$baseUrl/auth/login"),
      headers: {"Content-Type": "application/json"},
      body: jsonEncode({"username": username, "password": password}),
    );
    final data = jsonDecode(res.body) as Map<String, dynamic>;
    jwtToken = data["access_token"] as String?;
    return data;
  }

  Map<String, String> get _headers => {
        "Content-Type": "application/json",
        if (jwtToken != null) "Authorization": "Bearer $jwtToken",
      };

  Future<List<dynamic>> fetchWorkOrders() async {
    final res = await http.get(Uri.parse("$baseUrl/workorders"), headers: _headers);
    return jsonDecode(res.body) as List<dynamic>;
  }

  Future<void> completeWorkOrderOrQueue(String woId, double lat, double lon) async {
    final payload = {
      "status": "completed",
      "photo_url": "https://local/photos/$woId.jpg",
      "gps_lat": lat,
      "gps_lon": lon,
    };
    try {
      final res = await http.patch(
        Uri.parse("$baseUrl/workorders/$woId"),
        headers: _headers,
        body: jsonEncode(payload),
      );
      if (res.statusCode >= 300) throw Exception("HTTP ${res.statusCode}");
    } catch (_) {
      final box = await Hive.openBox("offline_wo_queue");
      await box.add({"wo_id": woId, "payload": payload});
    }
  }

  Future<int> flushOfflineQueue() async {
    final box = await Hive.openBox("offline_wo_queue");
    int flushed = 0;
    for (final key in box.keys.toList()) {
      final item = box.get(key) as Map;
      try {
        final res = await http.patch(
          Uri.parse("$baseUrl/workorders/${item['wo_id']}"),
          headers: _headers,
          body: jsonEncode(item["payload"]),
        );
        if (res.statusCode < 300) {
          await box.delete(key);
          flushed++;
        }
      } catch (_) {
        break;
      }
    }
    return flushed;
  }

  Future<Map<String, dynamic>> fetchConsumerAlerts(String consumerId) async {
    final res = await http.get(Uri.parse("$baseUrl/consumers/$consumerId/alerts"), headers: _headers);
    return jsonDecode(res.body) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> ackAlert(String consumerId, String alertId, String action) async {
    final res = await http.post(
      Uri.parse("$baseUrl/consumers/$consumerId/alerts/$alertId/ack?action=$action"),
      headers: _headers,
    );
    return jsonDecode(res.body) as Map<String, dynamic>;
  }
}
