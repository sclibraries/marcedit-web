import type { AdminAccess } from '../api/generated/admin-access';

export type AdminUser = AdminAccess['users'][number];

export type UserAction =
  | { kind: 'approve'; label: 'Approve' }
  | { kind: 'revoke'; label: 'Deny' | 'Revoke' }
  | { kind: 'role'; label: 'Make admin' | 'Make cataloger'; role: 'admin' | 'cataloger' };

export type AdminChange = {
  path: string;
  body: Record<string, string>;
};

export function orderedUsers(users: AdminAccess['users']): AdminAccess['users'] {
  return [...users].sort((left, right) => {
    if (left.status === 'pending' && right.status !== 'pending') {
      return -1;
    }
    if (left.status !== 'pending' && right.status === 'pending') {
      return 1;
    }
    return 0;
  });
}

export function actionsForUser(user: AdminUser): UserAction[] {
  if (user.status === 'pending') {
    const actions: UserAction[] = [{ kind: 'approve', label: 'Approve' }];
    if (!user.from_settings) {
      actions.push({ kind: 'revoke', label: 'Deny' });
    }
    return actions;
  }

  if (user.status === 'revoked') {
    return [{ kind: 'approve', label: 'Approve' }];
  }

  const actions: UserAction[] = [];
  if (!user.from_settings) {
    actions.push({ kind: 'revoke', label: 'Revoke' });
  }
  if (!user.from_settings || user.role === 'cataloger') {
    if (user.role === 'admin') {
      actions.push({ kind: 'role', label: 'Make cataloger', role: 'cataloger' });
    } else {
      actions.push({ kind: 'role', label: 'Make admin', role: 'admin' });
    }
  }
  return actions;
}

export function userChange(email: string, action: UserAction): AdminChange {
  if (action.kind === 'approve') {
    return { path: 'admin/users/approve', body: { email } };
  }
  if (action.kind === 'revoke') {
    return { path: 'admin/users/revoke', body: { email } };
  }
  return { path: 'admin/users/role', body: { email, role: action.role } };
}

export function domainChange(action: 'add' | 'remove', domain: string): AdminChange {
  return { path: `admin/domains/${action}`, body: { domain } };
}
