/** Codes the app reacts to. Any other code is shown with the server's own message. */
export type KnownCode =
  | 'broker_not_connected'
  | 'broker_unavailable'
  | 'challenge_expired'
  | 'challenge_mismatch'
  | 'challenge_not_found'
  | 'challenge_used'
  | 'unauthorized'
  | 'device_revoked'
  | 'kill_switch_on'
  | 'kill_switch_already_off'
  | 'portfolio_unavailable'
  | 'run_not_found'
  | 'signature_required'
  | 'ticket_already_decided'
  | 'ticket_expired'
  | 'ticket_not_found';

export type FailureKind =
  /** The Mac answered and said no. */
  | 'refused'
  /** Nothing answered at the address. */
  | 'unreachable'
  | 'timeout'
  /** Something answered, but not in the agreed format. */
  | 'invalid_response';

/** Every failure of the API client. Messages are safe to show and hold no secrets. */
export class ApiError extends Error {
  override readonly name = 'ApiError';

  constructor(
    readonly kind: FailureKind,
    message: string,
    readonly code: string | null = null,
    readonly status: number | null = null,
  ) {
    super(message);
  }

  is(code: KnownCode): boolean {
    return this.code === code;
  }

  /** The token no longer works, so only pairing again can help. */
  get needsPairing(): boolean {
    return this.is('unauthorized') || this.is('device_revoked');
  }

  /**
   * True when a request that changes something may have worked anyway. The app must
   * then read the present state, and must not send the same request again.
   */
  get outcomeIsUnknown(): boolean {
    return this.kind !== 'refused' || (this.status !== null && this.status >= 500);
  }
}

export function asApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  return new ApiError('invalid_response', 'Something went wrong in the app. Try again.');
}
