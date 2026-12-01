import { afterEach, expect, it, vi } from 'vitest';
import { apiChange, apiGet, type ApiResult } from './client';

const identity = {
  email: 'cataloger@example.invalid',
  outcome: 'approved',
  role: 'cataloger',
};
const errorBody = (code: string, message: string) => ({ error: { code, message } });
const cutOffJson = Symbol('cut-off JSON');

function apiResponse(status: number, marker: string | null, body: unknown): Response {
  return {
    status,
    headers: new Headers(marker ? { 'X-MarcEdit-Api': marker } : {}),
    json: async () => {
      if (body === cutOffJson) {
        throw new SyntaxError('Unexpected end of JSON input');
      }
      return body;
    },
  } as Response;
}

function opaqueRedirect(): Response {
  return {
    type: 'opaqueredirect',
    status: 0,
    headers: new Headers(),
  } as Response;
}

const sortingCases: Array<{
  name: string;
  response?: Response;
  rejects?: boolean;
  expected: ApiResult<unknown>;
}> = [
  {
    name: 'opaque redirect ends the session',
    response: opaqueRedirect(),
    expected: { kind: 'session-ended' },
  },
  {
    name: 'unmarked sign-in HTML ends the session',
    response: apiResponse(200, null, cutOffJson),
    expected: { kind: 'session-ended' },
  },
  {
    name: 'unmarked 401 ends the session',
    response: apiResponse(401, null, null),
    expected: { kind: 'session-ended' },
  },
  {
    name: 'unmarked 403 ends the session',
    response: apiResponse(403, null, null),
    expected: { kind: 'session-ended' },
  },
  {
    name: 'marked signed-out 401 ends the session',
    response: apiResponse(401, '1', errorBody('signed-out', 'Sign-in ended')),
    expected: { kind: 'session-ended' },
  },
  {
    name: 'marked 400 refuses with its error',
    response: apiResponse(400, '1', errorBody('bad-request-origin', 'Request origin did not match')),
    expected: { kind: 'refused', code: 'bad-request-origin', message: 'Request origin did not match' },
  },
  {
    name: 'marked 403 refuses with its error',
    response: apiResponse(403, '1', errorBody('forbidden', 'Access denied')),
    expected: { kind: 'refused', code: 'forbidden', message: 'Access denied' },
  },
  {
    name: 'marked 409 refuses with its error',
    response: apiResponse(409, '1', errorBody('identity-changed', 'Identity changed')),
    expected: { kind: 'refused', code: 'identity-changed', message: 'Identity changed' },
  },
  {
    name: 'marked 403 with cut-off error is unknown',
    response: apiResponse(403, '1', cutOffJson),
    expected: { kind: 'unknown' },
  },
  {
    name: 'marked 500 is unknown',
    response: apiResponse(500, '1', errorBody('server-error', 'Server error')),
    expected: { kind: 'unknown' },
  },
  {
    name: 'marked 403 with wrongly typed error fields is unknown',
    response: apiResponse(403, '1', { error: { code: 403, message: null } }),
    expected: { kind: 'unknown' },
  },
  {
    name: 'unmarked 502 is unknown',
    response: apiResponse(502, null, null),
    expected: { kind: 'unknown' },
  },
  {
    name: 'marked 200 with cut-off JSON is unknown',
    response: apiResponse(200, '1', cutOffJson),
    expected: { kind: 'unknown' },
  },
  { name: 'network failure is unknown', rejects: true, expected: { kind: 'unknown' } },
  {
    name: 'marked 200 JSON is saved',
    response: apiResponse(200, '1', identity),
    expected: { kind: 'saved', data: identity },
  },
];

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

it.each(sortingCases)('$name', async ({ response, rejects, expected }) => {
  vi.stubEnv('BASE_URL', '/marcedit-next/');
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);
  if (rejects) {
    fetchMock.mockRejectedValue(new Error('Network failure'));
  } else {
    fetchMock.mockResolvedValue(response as Response);
  }

  await expect(apiGet('me')).resolves.toEqual(expected);
});

it.each([
  {
    name: 'saved',
    response: apiResponse(200, '1', { changed: true }),
    expected: { kind: 'saved', data: { changed: true } },
  },
  {
    name: 'unknown',
    rejects: true,
    expected: { kind: 'unknown' },
  },
])('sends a change once as JSON when it is $name', async ({ response, rejects, expected }) => {
  vi.stubEnv('BASE_URL', '/marcedit-next/');
  const fetchMock = vi.fn<typeof fetch>();
  if (rejects) {
    fetchMock.mockRejectedValue(new Error('Network failure'));
  } else {
    fetchMock.mockResolvedValue(response as Response);
  }
  vi.stubGlobal('fetch', fetchMock);
  const openedAs = 'cataloger@example.invalid';
  const body = { email: 'other-cataloger@example.invalid', role: 'cataloger' };

  await expect(apiChange('admin/users', body, openedAs)).resolves.toEqual(expected);

  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(fetchMock).toHaveBeenCalledWith('/marcedit-next/api/v1/admin/users', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-MarcEdit-Request': openedAs,
    },
    body: JSON.stringify(body),
    redirect: 'manual',
    cache: 'no-store',
    credentials: 'same-origin',
  });
});
