import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:http/http.dart' as http;

import 'firebase_options.dart';

const apiUrl = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: 'http://192.168.1.18:8000',
);
const storage = FlutterSecureStorage();

// Retry temporary mobile-network failures and Render cold starts.
Future<http.Response> requestWithRetry(
  Future<http.Response> Function() request,
) async {
  const maxAttempts = 3;
  for (var attempt = 1; attempt <= maxAttempts; attempt++) {
    try {
      final response = await request();
      if (attempt < maxAttempts &&
          (response.statusCode == 502 ||
              response.statusCode == 503 ||
              response.statusCode == 504)) {
        await Future.delayed(Duration(seconds: attempt * 3));
        continue;
      }
      return response;
    } on SocketException {
      if (attempt == maxAttempts) rethrow;
      await Future.delayed(Duration(seconds: attempt * 3));
    } on TimeoutException {
      if (attempt == maxAttempts) rethrow;
      await Future.delayed(Duration(seconds: attempt * 3));
    } on HttpException {
      if (attempt == maxAttempts) rethrow;
      await Future.delayed(Duration(seconds: attempt * 3));
    }
  }
  throw Exception('Server request failed after retries');
}


@pragma('vm:entry-point')
Future<void> firebaseBackgroundHandler(RemoteMessage message) async {
  await Firebase.initializeApp(options: DefaultFirebaseOptions.currentPlatform);
}

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  await Firebase.initializeApp(options: DefaultFirebaseOptions.currentPlatform);

  FirebaseMessaging.onBackgroundMessage(firebaseBackgroundHandler);

  runApp(const TicketAlertApp());
}

class TicketAlertApp extends StatelessWidget {
  const TicketAlertApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      debugShowCheckedModeBanner: false,
      title: 'Budget Cinema',
      theme: ThemeData(
        useMaterial3: true,
        brightness: Brightness.dark,
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xFFFFC21C),
          brightness: Brightness.dark,
          surface: const Color(0xFF17152D),
        ),
        scaffoldBackgroundColor: const Color(0xFF0B0B20),
        appBarTheme: const AppBarTheme(
          backgroundColor: Color(0xFF100E24),
          foregroundColor: Colors.white,
          elevation: 0,
          centerTitle: false,
        ),
        inputDecorationTheme: InputDecorationTheme(
          filled: true,
          fillColor: const Color(0xFF201D3A),
          labelStyle: const TextStyle(color: Colors.white70),
          hintStyle: const TextStyle(color: Colors.white38),
          prefixIconColor: const Color(0xFFFFC21C),
          enabledBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(14),
            borderSide: const BorderSide(color: Color(0xFF40395F)),
          ),
          focusedBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(14),
            borderSide: const BorderSide(color: Color(0xFFFFC21C), width: 1.5),
          ),
        ),
        filledButtonTheme: FilledButtonThemeData(
          style: FilledButton.styleFrom(
            backgroundColor: const Color(0xFFFFC21C),
            foregroundColor: const Color(0xFF171329),
            textStyle: const TextStyle(fontWeight: FontWeight.bold),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(14),
            ),
          ),
        ),
        navigationBarTheme: const NavigationBarThemeData(
          backgroundColor: Color(0xFF100E24),
          indicatorColor: Color(0xFF40345F),
          labelTextStyle: WidgetStatePropertyAll(
            TextStyle(color: Colors.white70, fontWeight: FontWeight.w600),
          ),
          iconTheme: WidgetStatePropertyAll(
            IconThemeData(color: Colors.white70),
          ),
        ),
      ),
      home: const AppGate(),
    );
  }
}

// Check existing login session
class AppGate extends StatefulWidget {
  const AppGate({super.key});

  @override
  State<AppGate> createState() => _AppGateState();
}

class _AppGateState extends State<AppGate> {
  bool checking = true;
  bool loggedIn = false;
  StreamSubscription<String>? tokenRefreshSubscription;

  @override
  void initState() {
    super.initState();
    checkLogin();
  }

  Future<void> checkLogin() async {
    final token = await storage.read(key: 'access_token');

    if (token != null) {
      try {
        final response = await http
            .get(
              Uri.parse('$apiUrl/api/users/me'),
              headers: {'Authorization': 'Bearer $token'},
            )
            .timeout(const Duration(seconds: 60));

        loggedIn = response.statusCode == 200;
      } catch (_) {
        loggedIn = false;
      }

      if (!loggedIn) {
        await storage.delete(key: 'access_token');
      } else {
        await registerCurrentDevice(token);
        startTokenRefreshListener(token);
      }
    }

    if (mounted) {
      setState(() => checking = false);
    }
  }

  Future<void> registerToken(String jwt, String fcmToken) async {
    final response = await http
        .post(
          Uri.parse('$apiUrl/api/devices/register'),
          headers: {
            'Content-Type': 'application/json',
            'Authorization': 'Bearer $jwt',
          },
          body: jsonEncode({'fcm_token': fcmToken}),
        )
        .timeout(const Duration(seconds: 60));

    if (response.statusCode == 200) {
      await storage.write(key: 'fcm_token', value: fcmToken);
    }
  }

  Future<void> registerCurrentDevice(String jwt) async {
    try {
      final messaging = FirebaseMessaging.instance;
      final permission = await messaging.requestPermission(
        alert: true,
        badge: true,
        sound: true,
      );

      if (permission.authorizationStatus == AuthorizationStatus.denied) {
        return;
      }

      final fcmToken = await messaging.getToken();
      if (fcmToken != null) {
        await registerToken(jwt, fcmToken);
      }
    } catch (_) {
      // Login session remains valid if notification registration fails.
    }
  }

  void startTokenRefreshListener(String jwt) {
    tokenRefreshSubscription?.cancel();

    tokenRefreshSubscription = FirebaseMessaging.instance.onTokenRefresh.listen(
      (newToken) async {
        try {
          await registerToken(jwt, newToken);
        } catch (_) {
          // A later token refresh or login can retry registration.
        }
      },
    );
  }

  Future<void> logout() async {
    final jwt = await storage.read(key: 'access_token');
    final fcmToken = await storage.read(key: 'fcm_token');

    if (jwt != null && fcmToken != null) {
      try {
        await http
            .post(
              Uri.parse('$apiUrl/api/devices/deactivate'),
              headers: {
                'Content-Type': 'application/json',
                'Authorization': 'Bearer $jwt',
              },
              body: jsonEncode({'fcm_token': fcmToken}),
            )
            .timeout(const Duration(seconds: 60));
      } catch (_) {
        // Continue logout even if device deactivation fails.
      }
    }

    await tokenRefreshSubscription?.cancel();
    tokenRefreshSubscription = null;

    await storage.delete(key: 'fcm_token');
    await storage.delete(key: 'access_token');

    if (mounted) setState(() => loggedIn = false);
  }

  void onLogin() {
    setState(() => loggedIn = true);
    storage.read(key: 'access_token').then((jwt) {
      if (jwt != null && mounted) {
        startTokenRefreshListener(jwt);
      }
    });
  }

  @override
  void dispose() {
    tokenRefreshSubscription?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (checking) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }

    return loggedIn ? HomePage(onLogout: logout) : LoginPage(onLogin: onLogin);
  }
}

// Username and password login / registration
class LoginPage extends StatefulWidget {
  final VoidCallback onLogin;
  const LoginPage({super.key, required this.onLogin});
  @override
  State<LoginPage> createState() => _LoginPageState();
}
class _LoginPageState extends State<LoginPage> {
  final usernameController = TextEditingController();
  final passwordController = TextEditingController();
  final mobileController = TextEditingController();
  final emailController = TextEditingController();
  bool isRegistering = false, loading = false, obscurePassword = true;
  String? error;

  @override
  void dispose() {
    usernameController.dispose(); passwordController.dispose();
    mobileController.dispose(); emailController.dispose(); super.dispose();
  }

  Future<void> submit() async {
    final username = usernameController.text.trim();
    final password = passwordController.text;
    final mobile = mobileController.text.trim();
    final email = emailController.text.trim();
    if (username.length < 3) { setState(() => error = 'Username must be at least 3 characters'); return; }
    if (password.length < 8) { setState(() => error = 'Password must be at least 8 characters'); return; }
    if (isRegistering && mobile.length < 10) { setState(() => error = 'Enter a valid mobile number'); return; }

    setState(() { loading = true; error = null; });
    try {
      final endpoint = isRegistering ? '/api/users/register' : '/api/users/login';
      final payload = <String, dynamic>{'username': username, 'password': password};
      if (isRegistering) {
        payload['mobile_number'] = mobile;
        if (email.isNotEmpty) payload['email'] = email;
      }
      final response = await requestWithRetry(
        () => http.post(
          Uri.parse('$apiUrl$endpoint'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode(payload),
        ).timeout(const Duration(seconds: 60)),
      );
      final data = jsonDecode(response.body);
      final token = data is Map ? data['access_token']?.toString() : null;
      if (response.statusCode >= 200 && response.statusCode < 300 && token != null && token.isNotEmpty) {
        await storage.write(key: 'access_token', value: token);
        await registerFcmDevice(token);
        if (mounted) widget.onLogin();
      } else {
        final message = data is Map
            ? (data['detail']?.toString() ?? data['message']?.toString() ?? 'Login or registration failed')
            : 'Login or registration failed';
        if (mounted) setState(() => error = message);
      }
    } catch (_) {
      if (mounted) setState(() => error = 'Cannot connect to server. Please try again.');
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  Future<void> registerFcmDevice(String jwt) async {
    try {
      final messaging = FirebaseMessaging.instance;
      final permission = await messaging.requestPermission(alert: true, badge: true, sound: true);
      if (permission.authorizationStatus == AuthorizationStatus.denied) return;
      final fcmToken = await messaging.getToken();
      if (fcmToken == null) return;
      final response = await http.post(
        Uri.parse('$apiUrl/api/devices/register'),
        headers: {'Content-Type': 'application/json', 'Authorization': 'Bearer $jwt'},
        body: jsonEncode({'fcm_token': fcmToken}),
      ).timeout(const Duration(seconds: 60));
      if (response.statusCode == 200) await storage.write(key: 'fcm_token', value: fcmToken);
    } catch (_) {
      // Authentication remains successful if notification registration fails.
    }
  }

  Widget field(TextEditingController controller, String label, IconData icon,
      {TextInputType keyboardType = TextInputType.text}) {
    return TextField(
      controller: controller, enabled: !loading, keyboardType: keyboardType,
      autocorrect: false,
      decoration: InputDecoration(labelText: label, prefixIcon: Icon(icon), border: const OutlineInputBorder()),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(child: Center(child: SingleChildScrollView(
        padding: const EdgeInsets.all(25),
        child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 430),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            ClipRRect(borderRadius: BorderRadius.circular(20),
              child: Image.asset('assets/images/Budget_Cinema_Logo.png', width: 105, height: 105, fit: BoxFit.cover)),
            const SizedBox(height: 28),
            const Text('Budget Cinema', style: TextStyle(fontSize: 29, fontWeight: FontWeight.w800, color: Colors.white)),
            const SizedBox(height: 8),
            Text(isRegistering ? 'Create an account to receive ticket alerts.' : 'Sign in with your username and password.',
              style: const TextStyle(color: Colors.white70)),
            const SizedBox(height: 28),
            field(usernameController, 'Username', Icons.person_outline),
            const SizedBox(height: 16),
            TextField(controller: passwordController, enabled: !loading, obscureText: obscurePassword,
              decoration: InputDecoration(labelText: 'Password', prefixIcon: const Icon(Icons.lock_outline),
                suffixIcon: IconButton(onPressed: () => setState(() => obscurePassword = !obscurePassword),
                  icon: Icon(obscurePassword ? Icons.visibility_outlined : Icons.visibility_off_outlined)),
                border: const OutlineInputBorder())),
            if (isRegistering) ...[
              const SizedBox(height: 16),
              field(mobileController, 'Mobile number', Icons.phone_android, keyboardType: TextInputType.phone),
              const SizedBox(height: 16),
              field(emailController, 'Email (optional)', Icons.email_outlined, keyboardType: TextInputType.emailAddress),
            ],
            if (error != null) ...[const SizedBox(height: 14), Text(error!, style: const TextStyle(color: Colors.red))],
            const SizedBox(height: 22),
            SizedBox(width: double.infinity, height: 52,
              child: FilledButton(onPressed: loading ? null : submit,
                child: loading ? const SizedBox(width: 22, height: 22,
                  child: CircularProgressIndicator(strokeWidth: 2, color: Color(0xFF171329)))
                  : Text(isRegistering ? 'Create account' : 'Login'))),
            const SizedBox(height: 10),
            Center(child: TextButton(onPressed: loading ? null : () => setState(() {
              isRegistering = !isRegistering; error = null;
            }), child: Text(isRegistering ? 'Already have an account? Login' : 'New user? Create an account'))),
            const SizedBox(height: 8),
            const Center(child: Text('Password must contain at least 8 characters.',
              style: TextStyle(color: Colors.white54, fontSize: 12))),
          ]),
        ),
      ))),
    );
  }
}
class HomePage extends StatefulWidget {
  final Future<void> Function() onLogout;

  const HomePage({super.key, required this.onLogout});

  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage> {
  int selectedTab = 0;

  List<dynamic> theatres = [];
  String? selectedTheatreId;
  String? selectedMovieId;
  String? selectedShowDate;
  bool loadingTheatres = true;

  String mobileNumber = '';
  List<dynamic> shows = [];
  List<dynamic> subscriptions = [];
  List<dynamic> notifications = [];

  bool loadingShows = true;
  bool loadingSubscriptions = true;
  bool loadingNotifications = true;
  String? error;

  String? get currentStatus => null;

  @override
  void initState() {
    super.initState();
    loadAll();

    FirebaseMessaging.onMessage.listen((message) {
      if (!mounted) return;

      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            message.notification?.title ?? 'Ticket availability update',
          ),
        ),
      );

      loadNotifications();
      loadShows();
      loadSubscriptions();
    });

    FirebaseMessaging.onMessageOpenedApp.listen((_) {
      loadNotifications();
    });

    FirebaseMessaging.instance.getInitialMessage().then((message) {
      if (message != null) loadNotifications();
    });
  }

  Future<String?> getToken() async {
    return storage.read(key: 'access_token');
  }

  Future<Map<String, String>> authHeaders() async {
    final token = await getToken();
    return {
      'Content-Type': 'application/json',
      if (token != null) 'Authorization': 'Bearer $token',
    };
  }

  Future<void> loadAll() async {
    await loadProfile();
    await Future.wait([
      loadTheatres(),
      loadShows(),
      loadSubscriptions(),
      loadNotifications(),
    ]);
  }

  Future<void> loadTheatres() async {
    if (mounted) setState(() => loadingTheatres = true);

    try {
      final response = await http
          .get(Uri.parse('$apiUrl/api/theatres/'))
          .timeout(const Duration(seconds: 60));

      final data = jsonDecode(response.body);

      if (response.statusCode == 200 && mounted) {
        final all = data['theatres'] is List
            ? List<dynamic>.from(data['theatres'])
            : <dynamic>[];

        const allowed = {
          'PVR Grand Mall Velachery',
          'Cinepolis BSR Mall OMR Thoraipakkam',
        };

        final filtered = all.where((raw) {
          final item = Map<String, dynamic>.from(raw as Map);
          return allowed.contains(item['name']);
        }).toList();

        setState(() {
          theatres = filtered;
          if (selectedTheatreId != null &&
              !filtered.any((t) => t['id'].toString() == selectedTheatreId)) {
            selectedTheatreId = null;
          }
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() => error = 'Unable to load cinemas. Check connection.');
      }
    } finally {
      if (mounted) setState(() => loadingTheatres = false);
    }
  }

  Future<void> loadProfile() async {
    try {
      final response = await http
          .get(Uri.parse('$apiUrl/api/users/me'), headers: await authHeaders())
          .timeout(const Duration(seconds: 60));

      if (response.statusCode == 401) {
        await widget.onLogout();
        return;
      }

      if (response.statusCode == 200) {
        final data = jsonDecode(response.body);
        if (mounted) {
          setState(() {
            mobileNumber = data['user']?['mobile_number']?.toString() ?? '';
          });
        }
      }
    } catch (_) {}
  }

  Future<void> loadShows() async {
    if (mounted) setState(() => loadingShows = true);

    try {
      final response = await http
          .get(Uri.parse('$apiUrl/api/shows/'))
          .timeout(const Duration(seconds: 60));

      final data = jsonDecode(response.body);

      if (response.statusCode == 200 && mounted) {
        setState(() {
          shows = data['shows'] is List ? data['shows'] : [];
          error = null;
        });
      } else if (mounted) {
        setState(() => error = 'Unable to load shows.');
      }
    } catch (_) {
      if (mounted) setState(() => error = 'Cannot connect to server.');
    } finally {
      if (mounted) setState(() => loadingShows = false);
    }
  }

  Future<void> loadSubscriptions() async {
    if (mounted) setState(() => loadingSubscriptions = true);

    try {
      // The API identifies the account from the bearer token.
      final headers = await authHeaders();
      final response = await requestWithRetry(
        () => http
            .get(
              Uri.parse('$apiUrl/api/subscriptions/'),
              headers: headers,
            )
            .timeout(const Duration(seconds: 60)),
      );

      if (response.statusCode == 401) {
        await widget.onLogout();
        return;
      }

      final data = jsonDecode(response.body);
      if (response.statusCode == 200 && mounted) {
        setState(() {
          subscriptions = data['subscriptions'] is List
              ? List<dynamic>.from(data['subscriptions'])
              : <dynamic>[];
        });
      }
    } catch (_) {
      // Keep the current list if a temporary refresh fails.
    } finally {
      if (mounted) setState(() => loadingSubscriptions = false);
    }
  }

  Future<void> loadNotifications() async {
    if (mounted) setState(() => loadingNotifications = true);

    try {
      final response = await http
          .get(
            Uri.parse('$apiUrl/api/notifications/?limit=50'),
            headers: await authHeaders(),
          )
          .timeout(const Duration(seconds: 60));

      if (response.statusCode == 401) {
        await widget.onLogout();
        return;
      }

      final data = jsonDecode(response.body);

      if (response.statusCode == 200 && mounted) {
        setState(() {
          notifications = data['notifications'] is List
              ? data['notifications']
              : [];
        });
      }
    } catch (_) {
      // Keep the existing list if refresh fails.
    } finally {
      if (mounted) setState(() => loadingNotifications = false);
    }
  }

  Future<void> subscribe(Map show) async {
    final showId = show['id']?.toString();
    if (showId == null || showId.isEmpty) {
      showMessage('Invalid show. Please refresh and try again.');
      return;
    }

    try {
      final headers = await authHeaders();
      final response = await requestWithRetry(
        () => http
            .post(
              Uri.parse('$apiUrl/api/subscriptions/'),
              headers: headers,
              body: jsonEncode({'show_id': showId}),
            )
            .timeout(const Duration(seconds: 60)),
      );

      final data = jsonDecode(response.body);
      if (response.statusCode == 401) {
        await widget.onLogout();
      } else if (response.statusCode == 200 &&
          data is Map &&
          data['success'] == true) {
        // Reload the authenticated server list so the button state changes too.
        await loadSubscriptions();
        showMessage('Show added to My Alerts');
      } else {
        showMessage(
          data is Map
              ? (data['detail']?.toString() ?? 'Subscription failed')
              : 'Subscription failed',
        );
      }
    } catch (_) {
      showMessage('Could not connect to server.');
    }
  }

  Future<void> unsubscribe(Map item) async {
    final id = item['subscription_id']?.toString();
    if (id == null || id.isEmpty) return;

    try {
      final headers = await authHeaders();
      final response = await requestWithRetry(
        () => http
            .delete(
              Uri.parse('$apiUrl/api/subscriptions/$id'),
              headers: headers,
            )
            .timeout(const Duration(seconds: 60)),
      );

      final data = jsonDecode(response.body);
      if (response.statusCode == 401) {
        await widget.onLogout();
      } else if (response.statusCode == 200) {
        await loadSubscriptions();
        showMessage('Alert subscription removed');
      } else {
        showMessage(
          data is Map
              ? (data['detail']?.toString() ?? 'Unable to unsubscribe')
              : 'Unable to unsubscribe',
        );
      }
    } catch (_) {
      showMessage('Could not connect to server.');
    }
  }

  Future<void> markAsRead(String id) async {
    try {
      final response = await http.patch(
        Uri.parse('$apiUrl/api/notifications/$id/read'),
        headers: await authHeaders(),
      );

      if (response.statusCode == 200) {
        await loadNotifications();
      }
    } catch (_) {}
  }

  void showMessage(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(message)));
  }

  String formatDate(dynamic value) {
    if (value == null) return '';
    final date = DateTime.tryParse(value.toString());
    if (date == null) return value.toString();

    return '${date.day.toString().padLeft(2, '0')}/'
        '${date.month.toString().padLeft(2, '0')}/'
        '${date.year}';
  }

  String formatTime(dynamic value) {
    if (value == null) return '';
    final parts = value.toString().split(':');
    if (parts.length < 2) return value.toString();
    return '${parts[0]}:${parts[1]}';
  }

  Color statusColor(String status) {
    switch (status.toUpperCase()) {
      case 'AVAILABLE':
        return Colors.green;
      case 'FAST_FILLING':
        return Colors.orange;
      case 'ALMOST_FULL':
        return Colors.deepOrange;
      case 'SOLD_OUT':
        return Colors.red;
      default:
        return Colors.blueGrey;
    }
  }

  Widget statusChip(String status) {
    final color = statusColor(status);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 6),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.10),
        borderRadius: BorderRadius.circular(20),
      ),
      child: Text(
        status.replaceAll('_', ' '),
        style: TextStyle(
          color: color,
          fontWeight: FontWeight.bold,
          fontSize: 11,
        ),
      ),
    );
  }

  Widget showCard(Map item) {
    final id = item['id']?.toString() ?? '';
    final status = item['current_status']?.toString() ?? 'UNKNOWN';

    final alreadySubscribed = subscriptions.any(
      (sub) => sub['show_id']?.toString() == id,
    );

    return Card(
      color: const Color(0xFF17152D),
      elevation: 0,
      margin: const EdgeInsets.only(bottom: 13),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(17),
        side: BorderSide(color: const Color(0xFF383252)),
      ),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    item['movie_title']?.toString() ?? 'Movie',
                    style: const TextStyle(
                      fontSize: 17,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                ),
                statusChip(status),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              item['theatre_name']?.toString() ?? 'Theatre',
              style: const TextStyle(color: Colors.white70),
            ),
            const SizedBox(height: 13),
            Row(
              children: [
                const Icon(Icons.calendar_today, size: 15),
                const SizedBox(width: 6),
                Text(formatDate(item['show_date'])),
                const SizedBox(width: 15),
                const Icon(Icons.access_time, size: 15),
                const SizedBox(width: 6),
                Text(formatTime(item['show_time'])),
              ],
            ),
            const SizedBox(height: 9),
            Row(
              children: [
                const Icon(Icons.confirmation_number_outlined, size: 16),
                const SizedBox(width: 6),
                Text(item['ticket_tier']?.toString() ?? 'STANDARD'),
              ],
            ),
            const SizedBox(height: 15),
            SizedBox(
              width: double.infinity,
              child: alreadySubscribed
                  ? OutlinedButton.icon(
                      onPressed: null,
                      icon: const Icon(Icons.notifications_active),
                      label: const Text('Already in My Alerts'),
                    )
                  : FilledButton.icon(
                      onPressed: id.isEmpty ? null : () => subscribe(item),
                      icon: const Icon(Icons.notifications_active_outlined),
                      label: const Text('Get Availability Alert'),
                    ),
            ),
          ],
        ),
      ),
    );
  }

  Widget showsScreen() {
    final selectedTheatre = theatres
        .where((t) => t['id'].toString() == selectedTheatreId)
        .toList();

    final visibleShows = selectedTheatreId == null
        ? <Map<String, dynamic>>[]
        : shows
              .where(
                (raw) => raw['theatre_id']?.toString() == selectedTheatreId,
              )
              .map((raw) => Map<String, dynamic>.from(raw as Map))
              .toList();

    final grouped = <String, List<Map<String, dynamic>>>{};

    for (final show in visibleShows) {
      final movieId = show['movie_id']?.toString() ?? '';
      if (movieId.isNotEmpty) {
        grouped.putIfAbsent(movieId, () => []).add(show);
      }
    }

    final isMovieDetail = selectedMovieId != null;
    final movieShows = isMovieDetail
        ? (grouped[selectedMovieId] ?? <Map<String, dynamic>>[])
        : <Map<String, dynamic>>[];

    movieShows.sort((a, b) {
      final dateCompare = (a['show_date'] ?? '').toString().compareTo(
        (b['show_date'] ?? '').toString(),
      );
      if (dateCompare != 0) return dateCompare;
      return (a['show_time'] ?? '').toString().compareTo(
        (b['show_time'] ?? '').toString(),
      );
    });

    // Dates come directly from the collected show records.
    // No hardcoded Today/Tomorrow or fixed date range.
    final availableDates =
        movieShows
            .map((item) => item['show_date']?.toString() ?? '')
            .where((date) => date.isNotEmpty)
            .toSet()
            .toList()
          ..sort();

    final activeDate = availableDates.contains(selectedShowDate)
        ? selectedShowDate!
        : (availableDates.isNotEmpty ? availableDates.first : null);

    final dateShows = activeDate == null
        ? <Map<String, dynamic>>[]
        : movieShows
              .where((item) => item['show_date']?.toString() == activeDate)
              .toList();

    final movieTitle = movieShows.isNotEmpty
        ? movieShows.first['movie_title']?.toString() ?? 'Movie'
        : 'Movie';

    final movieLanguage = movieShows.isNotEmpty
        ? movieShows.first['language']?.toString() ?? ''
        : '';

    return RefreshIndicator(
      onRefresh: () async {
        await Future.wait([loadTheatres(), loadShows(), loadSubscriptions()]);
      },
      child: ListView(
        padding: const EdgeInsets.fromLTRB(18, 16, 18, 28),
        children: [
          Container(
            padding: const EdgeInsets.all(21),
            decoration: BoxDecoration(
              gradient: const LinearGradient(
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
                colors: [
                  Color(0xFF6842A5),
                  Color(0xFF302052),
                  Color(0xFF17132D),
                ],
              ),
              borderRadius: BorderRadius.circular(22),
              border: Border.all(color: const Color(0xFF8060B4)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'BUDGET CINEMA',
                  style: TextStyle(
                    color: Color(0xFFFFC21C),
                    fontWeight: FontWeight.w800,
                    letterSpacing: 2,
                    fontSize: 12,
                  ),
                ),
                const SizedBox(height: 12),
                Text(
                  isMovieDetail
                      ? movieTitle
                      : 'Your movie.\nYour showtime. Your alert.',
                  style: const TextStyle(
                    color: Colors.white,
                    fontSize: 25,
                    height: 1.2,
                    fontWeight: FontWeight.w900,
                  ),
                ),
                const SizedBox(height: 10),
                Text(
                  isMovieDetail
                      ? 'Choose a date and track your preferred showtime.'
                      : selectedTheatreId == null
                      ? 'Choose your cinema and track ticket availability.'
                      : 'Select a movie to view all collected show dates.',
                  style: const TextStyle(color: Colors.white70, fontSize: 13),
                ),
              ],
            ),
          ),
          const SizedBox(height: 22),

          if (selectedTheatreId == null) ...[
            const Text(
              'SELECT YOUR CINEMA',
              style: TextStyle(
                color: Color(0xFFFFC21C),
                fontSize: 12,
                letterSpacing: 1.5,
                fontWeight: FontWeight.w800,
              ),
            ),
            const SizedBox(height: 7),
            const Text(
              'Choose a theatre',
              style: TextStyle(fontSize: 23, fontWeight: FontWeight.w900),
            ),
            const SizedBox(height: 15),

            if (loadingTheatres)
              const Center(
                child: Padding(
                  padding: EdgeInsets.all(30),
                  child: CircularProgressIndicator(),
                ),
              )
            else if (theatres.isEmpty)
              const Padding(
                padding: EdgeInsets.all(24),
                child: Text('No cinemas available. Pull down to refresh.'),
              )
            else
              ...theatres.map((raw) {
                final theatre = Map<String, dynamic>.from(raw as Map);
                final name = theatre['name']?.toString() ?? 'Cinema';
                final isPvr = name.startsWith('PVR');

                return Card(
                  color: const Color(0xFF19162F),
                  elevation: 0,
                  margin: const EdgeInsets.only(bottom: 14),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(19),
                    side: const BorderSide(color: Color(0xFF40365E)),
                  ),
                  child: InkWell(
                    borderRadius: BorderRadius.circular(19),
                    onTap: () {
                      setState(() {
                        selectedTheatreId = theatre['id'].toString();
                        selectedMovieId = null;
                        selectedShowDate = null;
                      });
                    },
                    child: Padding(
                      padding: const EdgeInsets.all(18),
                      child: Row(
                        children: [
                          Container(
                            width: 58,
                            height: 58,
                            decoration: BoxDecoration(
                              color: const Color(0xFFFFC21C)
                                  .withValues(alpha: 0.12),
                              borderRadius: BorderRadius.circular(16),
                            ),
                            child: Icon(
                              isPvr ? Icons.movie_filter : Icons.theaters,
                              color: const Color(0xFFFFC21C),
                              size: 30,
                            ),
                          ),
                          const SizedBox(width: 15),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  name,
                                  style: const TextStyle(
                                    fontSize: 16,
                                    fontWeight: FontWeight.w800,
                                  ),
                                ),
                                const SizedBox(height: 6),
                                Text(
                                  theatre['city']?.toString() ?? 'Chennai',
                                  style: const TextStyle(
                                    color: Colors.white60,
                                    fontSize: 13,
                                  ),
                                ),
                                const SizedBox(height: 8),
                                const Text(
                                  'VIEW MOVIES',
                                  style: TextStyle(
                                    color: Color(0xFFFFC21C),
                                    fontSize: 11,
                                    fontWeight: FontWeight.w800,
                                    letterSpacing: 1,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          const Icon(
                            Icons.arrow_forward_ios,
                            color: Color(0xFFFFC21C),
                            size: 17,
                          ),
                        ],
                      ),
                    ),
                  ),
                );
              }),
          ] else ...[
            Row(
              children: [
                IconButton(
                  onPressed: () {
                    setState(() {
                      if (selectedMovieId != null) {
                        selectedMovieId = null;
                        selectedShowDate = null;
                      } else {
                        selectedTheatreId = null;
                      }
                    });
                  },
                  icon: const Icon(Icons.arrow_back, color: Color(0xFFFFC21C)),
                ),
                Expanded(
                  child: Text(
                    selectedTheatre.isEmpty
                        ? 'Selected cinema'
                        : selectedTheatre.first['name'].toString(),
                    style: const TextStyle(
                      fontSize: 17,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),

            if (loadingShows && shows.isEmpty)
              const Center(
                child: Padding(
                  padding: EdgeInsets.all(30),
                  child: CircularProgressIndicator(),
                ),
              )
            else if (error != null && shows.isEmpty)
              Padding(padding: const EdgeInsets.all(22), child: Text(error!))
            else if (isMovieDetail) ...[
              Text(
                movieTitle,
                style: const TextStyle(
                  fontSize: 23,
                  fontWeight: FontWeight.w900,
                ),
              ),
              if (movieLanguage.isNotEmpty) ...[
                const SizedBox(height: 6),
                _infoPill(Icons.language, movieLanguage),
              ],
              const SizedBox(height: 22),

              const Text(
                'SELECT SHOW DATE',
                style: TextStyle(
                  color: Color(0xFFFFC21C),
                  fontSize: 12,
                  letterSpacing: 1.5,
                  fontWeight: FontWeight.w800,
                ),
              ),
              const SizedBox(height: 12),

              if (availableDates.isEmpty)
                const Text('No collected dates available for this movie.')
              else
                SizedBox(
                  height: 82,
                  child: ListView.separated(
                    scrollDirection: Axis.horizontal,
                    itemCount: availableDates.length,
                    separatorBuilder: (_, __) => const SizedBox(width: 9),
                    itemBuilder: (context, index) {
                      final date = availableDates[index];
                      final selected = date == activeDate;
                      final parsed = DateTime.tryParse(date);

                      final dayLabel = parsed == null
                          ? date
                          : [
                              'MON',
                              'TUE',
                              'WED',
                              'THU',
                              'FRI',
                              'SAT',
                              'SUN',
                            ][parsed.weekday - 1];

                      final dateLabel = parsed == null
                          ? date
                          : '${parsed.day.toString().padLeft(2, '0')}/'
                                '${parsed.month.toString().padLeft(2, '0')}';

                      return InkWell(
                        borderRadius: BorderRadius.circular(14),
                        onTap: () {
                          setState(() => selectedShowDate = date);
                        },
                        child: Container(
                          width: 76,
                          padding: const EdgeInsets.symmetric(
                            horizontal: 8,
                            vertical: 10,
                          ),
                          decoration: BoxDecoration(
                            color: selected
                                ? const Color(0xFFFFC21C)
                                : const Color(0xFF19162F),
                            borderRadius: BorderRadius.circular(14),
                            border: Border.all(
                              color: selected
                                  ? const Color(0xFFFFC21C)
                                  : const Color(0xFF40365E),
                            ),
                          ),
                          child: Column(
                            mainAxisAlignment: MainAxisAlignment.center,
                            children: [
                              Text(
                                dayLabel,
                                style: TextStyle(
                                  color: selected
                                      ? const Color(0xFF17132D)
                                      : Colors.white60,
                                  fontSize: 11,
                                  fontWeight: FontWeight.w800,
                                ),
                              ),
                              const SizedBox(height: 5),
                              Text(
                                dateLabel,
                                style: TextStyle(
                                  color: selected
                                      ? const Color(0xFF17132D)
                                      : Colors.white,
                                  fontSize: 15,
                                  fontWeight: FontWeight.w900,
                                ),
                              ),
                            ],
                          ),
                        ),
                      );
                    },
                  ),
                ),

              const SizedBox(height: 24),
              Row(
                children: [
                  const Expanded(
                    child: Text(
                      'AVAILABLE SHOWTIMES',
                      style: TextStyle(
                        color: Color(0xFFFFC21C),
                        fontSize: 12,
                        letterSpacing: 1.3,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                  Text(
                    '${dateShows.length} shows',
                    style: const TextStyle(color: Colors.white60, fontSize: 12),
                  ),
                ],
              ),
              const SizedBox(height: 13),

              if (dateShows.isEmpty)
                const Padding(
                  padding: EdgeInsets.symmetric(vertical: 24),
                  child: Center(
                    child: Text('No showtimes collected for this date.'),
                  ),
                )
              else
                ...dateShows.map((item) {
                  final id = item['id']?.toString() ?? '';
                  final status =
                      item['current_status']?.toString() ?? 'UNKNOWN';
                  final alreadySubscribed = subscriptions.any(
                    (sub) => sub['show_id']?.toString() == id,
                  );
                  final format = item['format']?.toString();

                  return Container(
                    margin: const EdgeInsets.only(bottom: 12),
                    padding: const EdgeInsets.all(15),
                    decoration: BoxDecoration(
                      color: const Color(0xFF19162F),
                      borderRadius: BorderRadius.circular(16),
                      border: Border.all(color: const Color(0xFF40365E)),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            const Icon(
                              Icons.access_time,
                              size: 19,
                              color: Color(0xFFFFC21C),
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: Text(
                                formatTime(item['show_time']),
                                style: const TextStyle(
                                  fontSize: 19,
                                  fontWeight: FontWeight.w900,
                                ),
                              ),
                            ),
                            statusChip(status),
                          ],
                        ),
                        const SizedBox(height: 10),
                        Text(
                          '${item['ticket_tier'] ?? 'STANDARD'}  •  '
                          '${(format == null || format == 'UNKNOWN') ? 'Format unavailable' : format}',
                          style: const TextStyle(
                            color: Colors.white60,
                            fontSize: 12,
                          ),
                        ),
                        const SizedBox(height: 13),
                        SizedBox(
                          width: double.infinity,
                          child: alreadySubscribed
                              ? OutlinedButton.icon(
                                  onPressed: null,
                                  icon: const Icon(Icons.notifications_active),
                                  label: const Text('Already in My Alerts'),
                                )
                              : FilledButton.icon(
                                  onPressed: id.isEmpty
                                      ? null
                                      : () => subscribe(item),
                                  icon: const Icon(
                                    Icons.notifications_active_outlined,
                                  ),
                                  label: const Text('Get Availability Alert'),
                                ),
                        ),
                      ],
                    ),
                  );
                }),
            ] else ...[
              const Text(
                'NOW SHOWING',
                style: TextStyle(
                  color: Color(0xFFFFC21C),
                  fontSize: 12,
                  letterSpacing: 1.5,
                  fontWeight: FontWeight.w800,
                ),
              ),
              const SizedBox(height: 12),

              if (grouped.isEmpty)
                const Padding(
                  padding: EdgeInsets.all(25),
                  child: Text('No shows found for this cinema.'),
                )
              else
                ...grouped.entries.map((entry) {
                  final movieList = entry.value;
                  final first = movieList.first;
                  final title = first['movie_title']?.toString() ?? 'Movie';
                  final language = first['language']?.toString() ?? '';
                  final dates =
                      movieList
                          .map((item) => item['show_date']?.toString() ?? '')
                          .where((date) => date.isNotEmpty)
                          .toSet()
                          .toList()
                        ..sort();

                  final formats = movieList
                      .map((item) => item['format']?.toString() ?? 'UNKNOWN')
                      .where((format) => format != 'UNKNOWN')
                      .toSet()
                      .join(', ');

                  return Card(
                    color: const Color(0xFF19162F),
                    elevation: 0,
                    margin: const EdgeInsets.only(bottom: 14),
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(19),
                      side: const BorderSide(color: Color(0xFF40365E)),
                    ),
                    child: InkWell(
                      borderRadius: BorderRadius.circular(19),
                      onTap: () {
                        setState(() {
                          selectedMovieId = entry.key;
                          selectedShowDate = dates.isNotEmpty
                              ? dates.first
                              : null;
                        });
                      },
                      child: Padding(
                        padding: const EdgeInsets.all(17),
                        child: Row(
                          children: [
                            Container(
                              width: 54,
                              height: 65,
                              decoration: BoxDecoration(
                                color: const Color(0xFF30264A),
                                borderRadius: BorderRadius.circular(12),
                              ),
                              child: const Icon(
                                Icons.movie,
                                color: Color(0xFFFFC21C),
                                size: 30,
                              ),
                            ),
                            const SizedBox(width: 14),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    title,
                                    style: const TextStyle(
                                      fontSize: 17,
                                      fontWeight: FontWeight.w900,
                                    ),
                                  ),
                                  const SizedBox(height: 8),
                                  Wrap(
                                    spacing: 7,
                                    runSpacing: 6,
                                    children: [
                                      if (language.isNotEmpty)
                                        _infoPill(Icons.language, language),
                                      if (formats.isNotEmpty)
                                        _infoPill(Icons.high_quality, formats),
                                    ],
                                  ),
                                  const SizedBox(height: 9),
                                  Text(
                                    '${dates.length} collected dates  •  '
                                    '${movieList.length} showtimes',
                                    style: const TextStyle(
                                      color: Colors.white60,
                                      fontSize: 12,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                            const Icon(
                              Icons.arrow_forward_ios,
                              color: Color(0xFFFFC21C),
                              size: 17,
                            ),
                          ],
                        ),
                      ),
                    ),
                  );
                }),
            ],
          ],
        ],
      ),
    );
  }

  Widget _infoPill(IconData icon, String label) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 6),
      decoration: BoxDecoration(
        color: const Color(0xFF30264A),
        borderRadius: BorderRadius.circular(20),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 13, color: const Color(0xFFFFC21C)),
          const SizedBox(width: 5),
          Text(
            label,
            style: const TextStyle(fontSize: 11, color: Colors.white70),
          ),
        ],
      ),
    );
  }

  Widget subscriptionsScreen() {
    return RefreshIndicator(
      onRefresh: loadSubscriptions,
      child: ListView(
        padding: const EdgeInsets.all(17),
        children: [
          const Text(
            'My Alerts',
            style: TextStyle(fontSize: 22, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 5),
          const Text(
            'Shows you are tracking for ticket availability.',
            style: TextStyle(color: Colors.white70),
          ),
          const SizedBox(height: 17),
          if (loadingSubscriptions && subscriptions.isEmpty)
            const Center(child: CircularProgressIndicator())
          else if (subscriptions.isEmpty)
            const Padding(
              padding: EdgeInsets.all(30),
              child: Text(
                'You have not subscribed to any shows.\nGo to Find Shows to add an alert.',
                textAlign: TextAlign.center,
              ),
            )
          else
            ...subscriptions.map((raw) {
              final item = raw as Map;
              final status = item['current_status']?.toString() ?? 'UNKNOWN';

              return Card(
                color: const Color(0xFF17152D),
                elevation: 0,
                margin: const EdgeInsets.only(bottom: 12),
                child: Padding(
                  padding: const EdgeInsets.all(15),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        item['movie']?.toString() ?? 'Movie',
                        style: const TextStyle(
                          fontWeight: FontWeight.bold,
                          fontSize: 17,
                        ),
                      ),
                      const SizedBox(height: 6),
                      Text(item['theatre']?.toString() ?? 'Theatre'),
                      const SizedBox(height: 9),
                      Text(
                        '${formatDate(item['show_date'])}  •  '
                        '${formatTime(item['show_time'])}',
                      ),
                      const SizedBox(height: 8),
                      Row(
                        mainAxisAlignment: MainAxisAlignment.spaceBetween,
                        children: [
                          statusChip(status),
                          TextButton(
                            onPressed: () => unsubscribe(item),
                            child: const Text(
                              'Remove alert',
                              style: TextStyle(color: Colors.red),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              );
            }),
        ],
      ),
    );
  }

  Widget notificationsScreen() {
    return RefreshIndicator(
      onRefresh: loadNotifications,
      child: ListView(
        padding: const EdgeInsets.all(17),
        children: [
          const Text(
            'Notifications',
            style: TextStyle(fontSize: 22, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 15),
          if (loadingNotifications && notifications.isEmpty)
            const Center(child: CircularProgressIndicator())
          else if (notifications.isEmpty)
            const Padding(
              padding: EdgeInsets.all(30),
              child: Text(
                'No notifications yet.\nWe will alert you when your subscribed tickets become available.',
                textAlign: TextAlign.center,
              ),
            )
          else
            ...notifications.map((raw) {
              final item = raw as Map;
              final isRead = item['is_read'] == true;
              final id = item['id']?.toString() ?? '';

              return Card(
                color: const Color(0xFF17152D),
                elevation: 0,
                margin: const EdgeInsets.only(bottom: 10),
                child: ListTile(
                  onTap: (!isRead && id.isNotEmpty)
                      ? () => markAsRead(id)
                      : null,
                  leading: Icon(
                    Icons.confirmation_number_outlined,
                    color: isRead ? Colors.grey : const Color(0xFFFFC21C),
                  ),
                  title: Text(
                    item['title']?.toString() ?? 'Ticket update',
                    style: const TextStyle(fontWeight: FontWeight.bold),
                  ),
                  subtitle: Text(item['message']?.toString() ?? ''),
                  trailing: isRead
                      ? const Icon(Icons.done_all, color: Colors.grey)
                      : const Icon(
                          Icons.circle,
                          color: const Color(0xFFFFC21C),
                          size: 10,
                        ),
                ),
              );
            }),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final pages = [showsScreen(), subscriptionsScreen(), notificationsScreen()];

    return Scaffold(
      backgroundColor: const Color(0xFF0B0B20),
      body: SafeArea(
        child: Column(
          children: [
            Container(
              padding: const EdgeInsets.fromLTRB(18, 14, 14, 16),
              decoration: const BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                  colors: [Color(0xFF21183E), Color(0xFF100E24)],
                ),
                border: Border(bottom: BorderSide(color: Color(0xFF393052))),
              ),
              child: Row(
                children: [
                  ClipRRect(
                    borderRadius: BorderRadius.circular(13),
                    child: Image.asset(
                      'assets/images/Budget_Cinema_Logo.png',
                      width: 47,
                      height: 47,
                      fit: BoxFit.cover,
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          'BUDGET CINEMA',
                          style: TextStyle(
                            color: Color(0xFFFFC21C),
                            fontSize: 11,
                            fontWeight: FontWeight.w900,
                            letterSpacing: 1.7,
                          ),
                        ),
                        const SizedBox(height: 4),
                        Text(
                          selectedTab == 0
                              ? 'Get Alerts For Your Show'
                              : selectedTab == 1
                              ? 'Your ticket alerts'
                              : 'Latest updates',
                          style: const TextStyle(
                            color: Colors.white,
                            fontSize: 17,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                      ],
                    ),
                  ),
                  IconButton(
                    tooltip: 'Refresh',
                    onPressed: loadAll,
                    style: IconButton.styleFrom(
                      backgroundColor: const Color(0xFF30264A),
                      foregroundColor: const Color(0xFFFFC21C),
                    ),
                    icon: const Icon(Icons.refresh_rounded),
                  ),
                  const SizedBox(width: 5),
                  IconButton(
                    tooltip: 'Logout',
                    onPressed: widget.onLogout,
                    style: IconButton.styleFrom(
                      backgroundColor: const Color(0xFF30264A),
                      foregroundColor: Colors.white70,
                    ),
                    icon: const Icon(Icons.logout_rounded),
                  ),
                ],
              ),
            ),
            Expanded(
              child: IndexedStack(index: selectedTab, children: pages),
            ),
          ],
        ),
      ),
      bottomNavigationBar: NavigationBar(
        height: 72,
        backgroundColor: const Color(0xFF100E24),
        indicatorColor: const Color(0xFF40345F),
        selectedIndex: selectedTab,
        onDestinationSelected: (index) {
          setState(() => selectedTab = index);
        },
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.local_movies_outlined),
            selectedIcon: Icon(Icons.local_movies_rounded),
            label: 'Discover',
          ),
          NavigationDestination(
            icon: Icon(Icons.notifications_active_outlined),
            selectedIcon: Icon(Icons.notifications_active_rounded),
            label: 'My Alerts',
          ),
          NavigationDestination(
            icon: Icon(Icons.notifications_none_rounded),
            selectedIcon: Icon(Icons.notifications_rounded),
            label: 'Updates',
          ),
        ],
      ),
    );
  }
}
