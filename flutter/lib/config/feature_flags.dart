/// App feature flags — const bool (dead code eliminate ho jati hai).
/// Server ke `/settings/public` flags se ALAG hain (client switches).

/// Onboarding par joining-fee payment mandatory? (spec: false)
const bool kRequireOnboardingPayment = false;

/// Face attendance flow (enroll + face punch) on/off.
const bool kEnableFaceAttendance = true;

/// Background location ping sirf checked-in nurse ke liye (foreground svc).
const bool kEnableBackgroundLocation = true;

/// Razorpay checkout (create-order -> verify) — flag off par sirf UPI info.
const bool kEnableRazorpay = false; // keys pending (Open Question) — flip to true once keys arrive

/// App version badge — pubspec `version` se MATCH hona chahiye (CI check).
const String kAppVersionLabel = 'v1.0.0 (1)';
