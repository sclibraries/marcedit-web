// @vitest-environment jsdom

import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import AccessGate from '../access/AccessGate';
import App from '../App';
import type { AdminAccess } from '../api/generated/admin-access';
import AdminPage from './AdminPage';

const adminEmail = 'admin@example.invalid';
const pendingEmail = 'waiting@example.invalid';
const catalogerEmail = 'cataloger@example.invalid';
const revokedEmail = 'revoked@example.invalid';
const settingsEmail = 'settings@example.invalid';
const sharedDomain = 'team.invalid';
const settingsDomain = 'managed.invalid';

function apiResponse(status: number, body: unknown, marker: string | null = '1'): Response {
  return {
    status,
    headers: new Headers({ 'X-MarcEdit-Api': marker ?? '' }),
    json: async () => body,
  } as Response;
}

function user(
  email: string,
  status: AdminAccess['users'][number]['status'],
  role: AdminAccess['users'][number]['role'] = 'cataloger',
  fromSettings = false,
): AdminAccess['users'][number] {
  return {
    email,
    role,
    status,
    created_at: '2026-11-24T00:00:00Z',
    approved_at: status === 'approved' ? '2026-11-24T00:00:00Z' : null,
    approved_by: status === 'approved' ? adminEmail : null,
    from_settings: fromSettings,
  };
}

function accessList(): AdminAccess {
  return {
    users: [
      user(catalogerEmail, 'approved'),
      user(revokedEmail, 'revoked'),
      user(pendingEmail, 'pending'),
      user(adminEmail, 'approved', 'admin'),
      user(settingsEmail, 'approved', 'admin', true),
    ],
    domains: [
      { domain: sharedDomain, from_settings: false },
      { domain: settingsDomain, from_settings: true },
    ],
  };
}

function identity(role: 'admin' | 'cataloger') {
  return { email: role === 'admin' ? adminEmail : catalogerEmail, outcome: 'approved', role };
}

function renderAdminPage(fetchMock: ReturnType<typeof vi.fn<typeof fetch>>) {
  fetchMock.mockResolvedValueOnce(apiResponse(200, identity('admin')));
  fetchMock.mockResolvedValueOnce(apiResponse(200, accessList()));
  render(
    <MemoryRouter initialEntries={['/admin']}>
      <AccessGate><AdminPage /></AccessGate>
    </MemoryRouter>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  window.history.replaceState({}, '', '/marcedit-next/');
});

const savedChanges = [
  {
    label: 'approving a waiting person',
    target: pendingEmail,
    button: 'Approve',
    path: 'admin/users/approve',
    body: { email: pendingEmail },
    next: () => {
      const result = accessList();
      const waitingUser = result.users.find((item) => item.email === pendingEmail)!;
      waitingUser.status = 'approved';
      waitingUser.approved_at = '2026-11-25T00:00:00Z';
      waitingUser.approved_by = adminEmail;
      return result;
    },
    expected: 'cataloger · approved',
    absent: '',
  },
  {
    label: 'denying a waiting person',
    target: pendingEmail,
    button: 'Deny',
    path: 'admin/users/revoke',
    body: { email: pendingEmail },
    next: () => {
      const result = accessList();
      result.users.find((item) => item.email === pendingEmail)!.status = 'revoked';
      return result;
    },
    expected: 'cataloger · revoked',
    absent: '',
  },
  {
    label: 'changing a role',
    target: catalogerEmail,
    button: 'Make admin',
    path: 'admin/users/role',
    body: { email: catalogerEmail, role: 'admin' },
    next: () => {
      const result = accessList();
      result.users.find((item) => item.email === catalogerEmail)!.role = 'admin';
      return result;
    },
    expected: 'admin · approved',
    absent: '',
  },
  {
    label: 'adding a domain',
    target: 'new.invalid',
    button: 'Add',
    path: 'admin/domains/add',
    body: { domain: 'new.invalid' },
    next: () => {
      const result = accessList();
      result.domains.push({ domain: 'new.invalid', from_settings: false });
      return result;
    },
    expected: 'new.invalid',
    absent: '',
  },
  {
    label: 'removing a domain',
    target: sharedDomain,
    button: 'Remove',
    path: 'admin/domains/remove',
    body: { domain: sharedDomain },
    next: () => {
      const result = accessList();
      result.domains = result.domains.filter((item) => item.domain !== sharedDomain);
      return result;
    },
    expected: '',
    absent: sharedDomain,
  },
] as const;

it.each(savedChanges)('$label shows the access list returned by that change', async (change) => {
  vi.stubEnv('BASE_URL', '/marcedit-next/');
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);
  renderAdminPage(fetchMock);
  await screen.findByRole('heading', { name: 'People' });
  const peopleSection = screen.getByRole('heading', { name: 'People' }).closest('section')!;
  const orderedEmails = within(peopleSection).getAllByRole('listitem').map((row) =>
    row.querySelector('strong')?.textContent,
  );
  expect(orderedEmails).toEqual([
    pendingEmail,
    catalogerEmail,
    revokedEmail,
    adminEmail,
    settingsEmail,
  ]);
  expect(screen.getByRole('heading', { name: 'People' }).compareDocumentPosition(
    screen.getByRole('heading', { name: 'Domains' }),
  ) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  fetchMock.mockResolvedValueOnce(apiResponse(200, change.next()));

  let addField: HTMLInputElement | null = null;
  if (change.button === 'Add') {
    addField = screen.getByRole('textbox', { name: 'Add a domain' }) as HTMLInputElement;
    fireEvent.change(addField, {
      target: { value: 'new.invalid' },
    });
    addField.focus();
    fireEvent.submit(addField.closest('form')!);
  } else {
    const row = screen.getByText(change.target).closest('li');
    if (change.button === 'Remove') {
      fireEvent.click(within(row!).getByRole('button', { name: 'Remove' }));
    } else {
      fireEvent.click(within(row!).getByRole('button', { name: change.button }));
    }
  }

  if (change.expected) {
    if (change.target.includes('@')) {
      const changedRow = screen.getByText(change.target).closest('li')!;
      expect(await within(changedRow).findByText(change.expected)).toBeTruthy();
    } else {
      expect(await screen.findByText(change.expected)).toBeTruthy();
    }
  }
  if (change.absent) {
    await waitFor(() => expect(screen.queryByText(change.absent)).toBeNull());
  }
  if (change.button === 'Add') {
    expect(document.activeElement).toBe(addField);
  } else if (change.absent) {
    expect(document.activeElement).toBe(screen.getByRole('heading', { name: 'Domains' }));
  } else {
    expect(document.activeElement).toBe(screen.getByText(change.target));
  }
  expect(fetchMock).toHaveBeenCalledTimes(3);
  expect(fetchMock.mock.calls[2][0]).toContain(`/${change.path}`);
  expect(JSON.parse(String(fetchMock.mock.calls[2][1]?.body))).toEqual(change.body);
  expect(fetchMock.mock.calls[2][1]?.headers).toEqual({
    'Content-Type': 'application/json',
    'X-MarcEdit-Request': adminEmail,
  });
});

it('disables every change button while a saved response is pending', async () => {
  vi.stubEnv('BASE_URL', '/marcedit-next/');
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);
  let resolveChange!: (response: Response) => void;
  renderAdminPage(fetchMock);
  await screen.findByRole('heading', { name: 'People' });
  fetchMock.mockReturnValueOnce(new Promise<Response>((resolve) => { resolveChange = resolve; }));

  const pendingRow = screen.getByText(pendingEmail).closest('li')!;
  fireEvent.click(within(pendingRow).getByRole('button', { name: 'Approve' }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));

  const changeButtons = screen.getAllByRole('button');
  expect(changeButtons.length).toBeGreaterThan(0);
  expect(changeButtons.every((button) => (button as HTMLButtonElement).disabled)).toBe(true);

  await act(async () => { resolveChange(apiResponse(200, accessList())); });
  await waitFor(() => {
    const currentRow = screen.getByText(pendingEmail).closest('li')!;
    expect((within(currentRow).getByRole('button', { name: 'Approve' }) as HTMLButtonElement).disabled)
      .toBe(false);
  });
});

it('keeps a refused domain in the field, shows its message there, and leaves other changes usable', async () => {
  vi.stubEnv('BASE_URL', '/marcedit-next/');
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);
  renderAdminPage(fetchMock);
  await screen.findByRole('heading', { name: 'People' });
  fetchMock.mockResolvedValueOnce(apiResponse(409, {
    error: { code: 'from-settings', message: 'This domain is managed by service settings.' },
  }));

  const field = screen.getByRole('textbox', { name: 'Add a domain' }) as HTMLInputElement;
  fireEvent.change(field, { target: { value: 'locked.invalid' } });
  fireEvent.click(screen.getByRole('button', { name: 'Add' }));

  expect(await within(field.closest('form')!).findByText('This domain is managed by service settings.'))
    .toBeTruthy();
  expect(field.value).toBe('locked.invalid');
  expect((within(screen.getByText(pendingEmail).closest('li')!)
    .getByRole('button', { name: 'Approve' }) as HTMLButtonElement).disabled).toBe(false);

  fetchMock.mockResolvedValueOnce(apiResponse(404, {
    error: { code: 'not-found', message: 'No one with that email has signed in yet.' },
  }));
  const catalogerRow = screen.getByText(catalogerEmail).closest('li')!;
  fireEvent.click(within(catalogerRow).getByRole('button', { name: 'Revoke' }));
  expect(await within(catalogerRow)
    .findByText('No one with that email has signed in yet.')).toBeTruthy();
  expect(field.value).toBe('locked.invalid');
});

it('marks settings entries and hides their revoke, demote, and remove controls', async () => {
  vi.stubEnv('BASE_URL', '/marcedit-next/');
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);
  renderAdminPage(fetchMock);
  await screen.findByText(settingsEmail);

  const managedUser = screen.getByText(settingsEmail).closest('li')!;
  expect(within(managedUser).getByText('From settings')).toBeTruthy();
  expect(within(managedUser).queryByRole('button', { name: 'Revoke' })).toBeNull();
  expect(within(managedUser).queryByRole('button', { name: 'Make cataloger' })).toBeNull();
  const managedDomain = screen.getByText(settingsDomain).closest('li')!;
  expect(within(managedDomain).getByText('From settings')).toBeTruthy();
  expect(within(managedDomain).queryByRole('button', { name: 'Remove' })).toBeNull();
});

const selfChanges = [
  {
    button: 'Make cataloger',
    prompt: 'Remove your administrator role?',
    path: 'admin/users/role',
    body: { email: adminEmail, role: 'cataloger' },
  },
  {
    button: 'Revoke',
    prompt: 'Revoke your own access?',
    path: 'admin/users/revoke',
    body: { email: adminEmail },
  },
] as const;

it.each(selfChanges)('$button on your own account asks before saving and reloads after confirmation', async (change) => {
  vi.stubEnv('BASE_URL', '/marcedit-next/');
  const fetchMock = vi.fn<typeof fetch>();
  const assign = vi.fn();
  vi.stubGlobal('fetch', fetchMock);
  vi.stubGlobal('location', { assign });
  renderAdminPage(fetchMock);
  await screen.findByRole('heading', { name: 'People' });
  const ownRow = screen.getByText(adminEmail).closest('li')!;

  fireEvent.click(within(ownRow).getByRole('button', { name: change.button }));
  expect(within(ownRow).getByText(change.prompt)).toBeTruthy();
  fireEvent.click(within(ownRow).getByRole('button', { name: 'Cancel' }));
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(document.activeElement).toBe(screen.getByText(adminEmail));

  const currentOwnRow = screen.getByText(adminEmail).closest('li')!;
  fireEvent.click(within(currentOwnRow).getByRole('button', { name: change.button }));
  fetchMock.mockResolvedValueOnce(apiResponse(200, accessList()));
  fireEvent.click(within(currentOwnRow).getByRole('button', { name: 'Confirm' }));
  await waitFor(() => expect(assign).toHaveBeenCalledWith('/marcedit-next/'));
  expect(fetchMock.mock.calls[2][0]).toContain(`/${change.path}`);
  expect(JSON.parse(String(fetchMock.mock.calls[2][1]?.body))).toEqual(change.body);
});

it('locks changes after an unknown result until the access list reload succeeds', async () => {
  vi.stubEnv('BASE_URL', '/marcedit-next/');
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);
  renderAdminPage(fetchMock);
  await screen.findByRole('heading', { name: 'People' });
  fetchMock.mockResolvedValueOnce(apiResponse(503, {}));
  fetchMock.mockResolvedValueOnce(apiResponse(503, {}));

  const pendingRow = screen.getByText(pendingEmail).closest('li')!;
  fireEvent.click(within(pendingRow).getByRole('button', { name: 'Approve' }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));

  expect(await screen.findByText("We couldn't confirm whether this was saved.")).toBeTruthy();
  const loadAgain = await screen.findByRole('button', { name: 'Load again' });
  await waitFor(() => expect((loadAgain as HTMLButtonElement).disabled).toBe(false));
  expect(screen.queryByText(/not saved/i)).toBeNull();
  expect(screen.getAllByRole('button')
    .filter((button) => button.textContent !== 'Load again')
    .every((button) => (button as HTMLButtonElement).disabled)).toBe(true);
  expect((within(pendingRow).getByRole('button', { name: 'Approve' }) as HTMLButtonElement).disabled)
    .toBe(true);

  const refreshed = accessList();
  const waitingUser = refreshed.users.find((item) => item.email === pendingEmail)!;
  waitingUser.status = 'approved';
  waitingUser.approved_at = '2026-11-25T00:00:00Z';
  waitingUser.approved_by = adminEmail;
  fetchMock.mockResolvedValueOnce(apiResponse(200, refreshed));
  fireEvent.click(screen.getByRole('button', { name: 'Load again' }));
  await waitFor(() => {
    const refreshedRow = screen.getByText(pendingEmail).closest('li')!;
    expect(refreshedRow.textContent).toContain('cataloger · approved');
  });
  expect(await screen.findByText("We couldn't confirm whether this was saved.")).toBeTruthy();
  await waitFor(() => {
    const refreshedRow = screen.getByText(pendingEmail).closest('li')!;
    expect((within(refreshedRow).getByRole('button', { name: 'Revoke' }) as HTMLButtonElement).disabled)
      .toBe(false);
  });

  const accessLoads = fetchMock.mock.calls.filter(([url, init]) =>
    String(url).endsWith('/admin/access') && !init?.method,
  );
  expect(accessLoads).toHaveLength(3);
});

it('shows the Admin link only to admins and shows the API refusal to a cataloger at /admin', async () => {
  vi.stubEnv('BASE_URL', '/marcedit-next/');
  window.history.replaceState({}, '', '/marcedit-next/');
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockResolvedValueOnce(apiResponse(200, identity('admin')));
  render(<App />);

  const adminLink = await screen.findByRole('link', { name: 'Admin' });
  fetchMock.mockResolvedValueOnce(apiResponse(200, accessList()));
  fireEvent.click(adminLink);
  expect(await screen.findByRole('heading', { name: 'People' })).toBeTruthy();

  cleanup();
  window.history.replaceState({}, '', '/marcedit-next/admin');
  fetchMock.mockReset();
  fetchMock.mockResolvedValueOnce(apiResponse(200, identity('cataloger')));
  fetchMock.mockResolvedValueOnce(apiResponse(403, {
    error: { code: 'admin-only', message: 'Administrator access is required.' },
  }));
  render(<App />);

  expect(await screen.findByText('Administrator access is required.')).toBeTruthy();
  expect(within(screen.getByRole('navigation')).queryByRole('link', { name: 'Admin' })).toBeNull();
  expect(screen.queryByRole('heading', { name: 'People' })).toBeNull();
  expect(screen.queryByText(pendingEmail)).toBeNull();
});
