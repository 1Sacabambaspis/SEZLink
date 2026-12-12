"use client";

import { createContext, useContext } from "react";
import type { SMESummary, UserSummary } from "./types";

/** Who is signed in, for pages that show or hide actions which change the business's records. */
export interface Session {
  user: UserSummary | null;
  sme: SMESummary | null;
  /** True for an owner or an administrator: the roles allowed to confirm evidence and record reviews. */
  canEdit: boolean;
}

export const SessionContext = createContext<Session>({ user: null, sme: null, canEdit: false });

export function useSession(): Session {
  return useContext(SessionContext);
}
