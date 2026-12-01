import type { SmithMetadataStudioAPIError } from './generated/error';

export type ApiResult<T> =
  | { kind: 'saved'; data: T }
  | { kind: 'refused'; code: string; message: string }
  | { kind: 'session-ended' }
  | { kind: 'unknown' };

function isApiError(value: unknown): value is SmithMetadataStudioAPIError {
  if (typeof value !== 'object' || value === null || !('error' in value)) {
    return false;
  }

  const error = value.error;
  return typeof error === 'object'
    && error !== null
    && 'code' in error
    && typeof error.code === 'string'
    && 'message' in error
    && typeof error.message === 'string';
}

async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<ApiResult<T>> {
  try {
    const response = await fetch(`${import.meta.env.BASE_URL}api/v1/${path}`, {
      ...init,
      redirect: 'manual',
      cache: 'no-store',
      credentials: 'same-origin',
    });

    if (response.type === 'opaqueredirect') {
      return { kind: 'session-ended' };
    }

    const marked = response.headers.get('X-MarcEdit-Api') === '1';
    if (!marked) {
      if ([200, 401, 403].includes(response.status)) {
        return { kind: 'session-ended' };
      }
      return { kind: 'unknown' };
    }

    if (response.status >= 200 && response.status < 300) {
      return { kind: 'saved', data: await response.json() as T };
    }

    if (response.status >= 400 && response.status < 500) {
      const body: unknown = await response.json();
      if (!isApiError(body)) {
        return { kind: 'unknown' };
      }
      if (response.status === 401 && body.error.code === 'signed-out') {
        return { kind: 'session-ended' };
      }
      return { kind: 'refused', code: body.error.code, message: body.error.message };
    }

    return { kind: 'unknown' };
  } catch {
    return { kind: 'unknown' };
  }
}

export function apiGet<T = unknown>(path: string): Promise<ApiResult<T>> {
  return apiRequest<T>(path);
}

export async function apiChange<T = unknown>(
  path: string,
  body: unknown,
  openedAs: string,
): Promise<ApiResult<T>> {
  try {
    return await apiRequest<T>(path, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-MarcEdit-Request': openedAs,
      },
      body: JSON.stringify(body),
    });
  } catch {
    return { kind: 'unknown' };
  }
}
