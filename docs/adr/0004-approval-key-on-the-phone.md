# ADR 0004: The approval key is in the Keychain, not the Secure Enclave

**Status:** accepted for paper trading. Review it before any other use.

**Context.** An approval is a P-256 signature that needs Face ID each time. The
strongest place for the key is the Secure Enclave, which signs without ever
releasing it. No library maintained by Expo offers that, so it would take a native
module of our own, and nobody has built or reviewed one yet.

**Decision.** Create the key in JavaScript with `@noble/curves`, a small library
whose only dependency is by the same author. Security firms have audited several
releases, most recently 2.3.0 in August 2026. We use 2.5.2, which is newer than that. Use random bytes from
iOS. Keep the key in the Keychain through `expo-secure-store` with
`requireAuthentication` and `WHEN_PASSCODE_SET_THIS_DEVICE_ONLY`.

**What iOS guarantees**

- Reading the key needs Face ID every time. The passcode is not accepted instead.
- Adding or resetting a face makes the key unreadable for good (`biometryCurrentSet`).
- The key is not synced, and a backup cannot restore it to another phone.
- Turning off the phone's passcode deletes the key.

**What is weaker than a Secure Enclave key**

- For a moment during each approval, and once during pairing, the key is in the
  app's memory. Our copies are overwritten, but JavaScript text cannot be, so parts
  may remain until the memory is reused.
- Malicious code inside the app could copy the key while it is in use. A Secure
  Enclave key could be misused at that moment, but never copied.
- iOS protects reading the key, not what is signed. The app must show the right content.
- JavaScript cannot promise constant-time arithmetic.

**Consequences.** The app has few dependencies, a lockfile and no remote updates or
third-party services. There is no fallback: without Face ID, approvals are off.
Simulators do not ask for Face ID and Expo Go cannot, so test this on a real iPhone. The API sees only a public key and signatures, so moving
to the Secure Enclave later needs a new pairing and no change on the Mac.
