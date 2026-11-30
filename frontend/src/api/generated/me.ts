export interface SmithMetadataStudioAPIIdentity {
  email: string;
  outcome: "approved" | "pending" | "revoked";
  role: ("admin" | "cataloger") | null;
}
