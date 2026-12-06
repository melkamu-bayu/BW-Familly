package com.example.assetflow_mobile

import io.flutter.embedding.android.FlutterFragmentActivity

// local_auth (biometric unlock) requires a FragmentActivity; with the plain
// FlutterActivity every biometric prompt failed with "no_fragment_activity".
class MainActivity : FlutterFragmentActivity()
