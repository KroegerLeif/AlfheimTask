export interface SystemStatusSnapshot {
  state: "online" | "degraded" | "offline";
  backendReachable: boolean;
  databaseReady: boolean;
  version: string | null;
}
