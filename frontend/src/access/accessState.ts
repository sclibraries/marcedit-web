import type { ApiResult } from '../api/client';
import type { SmithMetadataStudioAPIIdentity } from '../api/generated/me';

export type AccessState =
  | { kind: 'checking' }
  | { kind: 'approved'; email: string; role: SmithMetadataStudioAPIIdentity['role'] }
  | { kind: 'pending' }
  | { kind: 'revoked' }
  | { kind: 'sign-in-needed' }
  | { kind: 'cannot-check' }
  | { kind: 'covered'; email: string; role: SmithMetadataStudioAPIIdentity['role'] }
  | { kind: 'ended' };

type Identity = Pick<SmithMetadataStudioAPIIdentity, 'email' | 'outcome' | 'role'>;

function readIdentity(value: unknown): Identity | null {
  if (typeof value !== 'object' || value === null) {
    return null;
  }

  const candidate = value as Record<string, unknown>;
  if (typeof candidate.email !== 'string'
    || !['approved', 'pending', 'revoked'].includes(candidate.outcome as string)) {
    return null;
  }

  const role = candidate.role === 'admin' || candidate.role === 'cataloger'
    ? candidate.role
    : null;

  return {
    email: candidate.email,
    outcome: candidate.outcome as Identity['outcome'],
    role,
  };
}

export function accessStateFromMe(result: ApiResult<unknown>): AccessState {
  if (result.kind === 'session-ended') {
    return { kind: 'sign-in-needed' };
  }

  if (result.kind !== 'saved') {
    return { kind: 'cannot-check' };
  }

  const identity = readIdentity(result.data);
  if (!identity) {
    return { kind: 'cannot-check' };
  }

  if (identity.outcome === 'approved') {
    return { kind: 'approved', email: identity.email, role: identity.role };
  }
  return { kind: identity.outcome };
}

export function accessStateAfterCall(
  state: AccessState,
  result: ApiResult<unknown>,
): AccessState {
  if (state.kind === 'ended') {
    return state;
  }

  if (result.kind === 'session-ended') {
    if (state.kind === 'approved' || state.kind === 'covered') {
      return { kind: 'covered', email: state.email, role: state.role };
    }
  }

  if (result.kind === 'refused'
    && (result.code === 'not-approved' || result.code === 'identity-changed')) {
    return { kind: 'ended' };
  }

  return state;
}

export function accessStateAfterFocus(
  state: AccessState,
  result: ApiResult<unknown>,
): AccessState {
  if (state.kind !== 'covered') {
    return state;
  }

  if (result.kind === 'refused'
    && (result.code === 'not-approved' || result.code === 'identity-changed')) {
    return { kind: 'ended' };
  }

  if (result.kind !== 'saved') {
    return state;
  }

  const identity = readIdentity(result.data);
  if (!identity) {
    return state;
  }

  if (identity.email !== state.email || identity.outcome !== 'approved') {
    return { kind: 'ended' };
  }

  return { kind: 'approved', email: identity.email, role: identity.role };
}
