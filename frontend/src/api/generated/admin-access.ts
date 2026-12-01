export interface AdminAccess {
  users: {
    email: string;
    role: "admin" | "cataloger";
    status: "approved" | "pending" | "revoked";
    created_at: string;
    approved_at: string | null;
    approved_by: string | null;
    from_settings: boolean;
  }[];
  domains: {
    domain: string;
    from_settings: boolean;
  }[];
}
