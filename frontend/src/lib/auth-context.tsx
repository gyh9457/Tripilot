'use client';

import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { api, beginAuthSession, invalidateAuthSession, subscribeAuthInvalidated } from '@/lib/api';
import { User } from '@/types';

interface AuthState {
  user: User | null;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, display_name?: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const epoch = useRef(0);

  useEffect(() => {
    const unsubscribe = subscribeAuthInvalidated(() => {
      epoch.current += 1;
      setUser(null);
      setIsLoading(false);
    });
    const initialEpoch = epoch.current;
    api.auth
      .me()
      .then((userData) => {
        if (epoch.current === initialEpoch) setUser(userData);
      })
      .catch(() => {
        if (epoch.current === initialEpoch) setUser(null);
      })
      .finally(() => {
        if (epoch.current === initialEpoch) setIsLoading(false);
      });
    return unsubscribe;
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const userData = await api.auth.login({ email, password });
    epoch.current += 1;
    beginAuthSession();
    setIsLoading(false);
    setUser(userData);
  }, []);

  const register = useCallback(async (email: string, password: string, display_name?: string) => {
    const userData = await api.auth.register({ email, password, display_name });
    epoch.current += 1;
    beginAuthSession();
    setIsLoading(false);
    setUser(userData);
  }, []);

  const logout = useCallback(async () => {
    await api.auth.logout();
    invalidateAuthSession();
    setUser(null);
  }, []);

  return (
    <AuthContext.Provider value={{ user, isLoading, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}
