import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import {
  broadcastAuthEvent,
  clearAccessToken,
  onSessionExpired,
  refreshAccessTokenSingleFlight,
  setAccessToken,
  subscribeAuthBroadcast,
} from "./api/client";
import { authApi, userApi } from "./api/services";
import { User } from "./types";

export interface AuthContextType {
  user: User | null;
  loading: boolean;
  sessionMessage: string | null;
  clearSessionMessage: () => void;
  loginWithToken: (token: string) => Promise<User>;
  refreshUser: () => Promise<User | null>;
  updateLocalUser: (updated: User) => void;
  logout: (options?: { revokeAll?: boolean }) => Promise<void>;
}

export const AuthContext = createContext<AuthContextType>({
  user: null,
  loading: true,
  sessionMessage: null,
  clearSessionMessage: () => {},
  loginWithToken: async () => {
    throw new Error("AuthProvider not initialized");
  },
  refreshUser: async () => null,
  updateLocalUser: () => {},
  logout: async () => {},
});

export function useAuth(): AuthContextType {
  return useContext(AuthContext);
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [sessionMessage, setSessionMessage] = useState<string | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const clearSessionMessage = useCallback(() => {
    setSessionMessage(null);
  }, []);

  const fetchAndSetUser = useCallback(async (): Promise<User | null> => {
    try {
      const profile = await userApi.getMe();
      if (mountedRef.current) {
        setUser(profile);
      }
      return profile;
    } catch {
      clearAccessToken();
      if (mountedRef.current) {
        setUser(null);
      }
      return null;
    }
  }, []);

  const loginWithToken = useCallback(
    async (token: string): Promise<User> => {
      setSessionMessage(null);
      setAccessToken(token);
      try {
        const profile = await userApi.getMe();
        if (mountedRef.current) {
          setUser(profile);
        }
        broadcastAuthEvent("SESSION_UPDATED");
        return profile;
      } catch (err) {
        clearAccessToken();
        if (mountedRef.current) {
          setUser(null);
        }
        throw err;
      }
    },
    []
  );

  const refreshUser = useCallback(async (): Promise<User | null> => {
    return fetchAndSetUser();
  }, [fetchAndSetUser]);

  const updateLocalUser = useCallback((updated: User) => {
    setUser(updated);
  }, []);

  const logout = useCallback(async (options?: { revokeAll?: boolean }) => {
    try {
      await authApi.logout(Boolean(options?.revokeAll));
    } catch {
      // Clear local session state even if session was already invalidated server-side
    } finally {
      clearAccessToken();
      try {
        window.localStorage.removeItem("token");
      } catch {
        // Ignore storage errors
      }
      if (mountedRef.current) {
        setUser(null);
      }
      broadcastAuthEvent("LOGOUT");
    }
  }, []);

  useEffect(() => {
    // Scrub any legacy insecure localStorage JWTs on startup
    try {
      window.localStorage.removeItem("token");
    } catch {
      // Ignore storage errors
    }

    let cancelled = false;
    (async () => {
      try {
        const refreshed = await refreshAccessTokenSingleFlight({ silentOnUnauthorized: true });
        if (!cancelled && refreshed) {
          await fetchAndSetUser();
        }
      } finally {
        if (!cancelled && mountedRef.current) {
          setLoading(false);
        }
      }
    })();

    const unsubExpired = onSessionExpired((reason) => {
      if (mountedRef.current) {
        setUser(null);
        if (reason) {
          setSessionMessage(reason);
        }
      }
    });

    const unsubBroadcast = subscribeAuthBroadcast((eventType) => {
      if (eventType === "LOGOUT" || eventType === "SESSION_EXPIRED") {
        clearAccessToken();
        if (mountedRef.current) {
          setUser(null);
          if (eventType === "SESSION_EXPIRED") {
            setSessionMessage("Your session expired. Please sign in again.");
          }
        }
      } else if (eventType === "SESSION_UPDATED") {
        void (async () => {
          const tok = await refreshAccessTokenSingleFlight({ silentOnUnauthorized: true });
          if (tok && mountedRef.current) {
            await fetchAndSetUser();
          }
        })();
      }
    });

    return () => {
      cancelled = true;
      unsubExpired();
      unsubBroadcast();
    };
  }, [fetchAndSetUser]);

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        sessionMessage,
        clearSessionMessage,
        loginWithToken,
        refreshUser,
        updateLocalUser,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};
