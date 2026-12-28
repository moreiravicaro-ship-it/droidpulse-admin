'use client';

import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';
import axios from 'axios';

export interface License {
  id: number;
  client_email: string;
  license_key: string;
  max_devices: number;
  status: string;
  expires_at: string;
  days_remaining: number;
  active_devices_count: number;
}

export interface Device {
  id: number;
  instance_uid: string;
  adb_port: number;
  city_target: string;
  status: string;
  current_lat?: number;
  current_lon?: number;
  current_proxy_ip?: string;
  current_proxy_city?: string;
  total_shift_hours: number;
  total_data_mb: number;
  total_gps_updates: number;
  last_heartbeat?: string;
  provider?: string;
  provider_status?: string;
  proxy_status?: string;
  simulated?: boolean;
  external_device_id?: string;
  proxy_protocol?: string;
  proxy_host?: string;
  proxy_port?: number;
  proxy_username?: string;
  license_id?: number;
}

export interface Shift {
  id: number;
  device_id: number;
  duration_hours: number;
  status: string;
  started_at?: string;
  ended_at?: string;
  gps_updates_count: number;
  proxy_rotations_count: number;
  data_mb_used: number;
}

export interface AdminStats {
  total_licenses: number;
  active_licenses: number;
  expired_licenses: number;
  total_devices: number;
  running_devices: number;
  total_shifts_today: number;
  active_shifts: number;
  revenue_estimate_monthly: number;
  proxy_usage_gb: number;
  total_customers?: number;
  queued_tasks?: number;
  provider_mode?: string;
}

interface AuthState {
  isAuthenticated: boolean;
  adminToken: string | null;
  license: License | null;
  licenses: License[];
  devices: Device[];
  shifts: Shift[];
  stats: AdminStats | null;
  isLoading: boolean;
  error: string | null;

  login: (email: string, password: string, totpCode?: string) => Promise<void>;
  logout: () => void;
  fetchLicense: () => Promise<void>;
  fetchLicenses: () => Promise<void>;
  refreshAll: () => Promise<void>;
  fetchDevices: () => Promise<void>;
  fetchShifts: () => Promise<void>;
  fetchStats: () => Promise<void>;
  createLicense: (data: CreateLicenseData) => Promise<License>;
  startShift: (hours: number) => Promise<void>;
  stopShift: (reason: string) => Promise<void>;
  rotateProxy: (deviceId: number) => Promise<void>;
  deleteDevice: (deviceId: number) => Promise<void>;
}

interface CreateLicenseData {
  client_email: string;
  max_devices: number;
  days_valid: number;
  city_target: string;
  base_lat: number;
  base_lon: number;
}

const API_URL = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').replace(/\/$/, '');

function extractItems<T>(data: any): T[] {
  if (Array.isArray(data)) return data;
  if (Array.isArray(data?.items)) return data.items;
  if (Array.isArray(data?.results)) return data.results;
  if (Array.isArray(data?.data)) return data.data;
  return [];
}

function apiError(error: any, fallback: string): string {
  return error?.response?.data?.detail || error?.response?.data?.error || error?.message || fallback;
}

const api = axios.create({
  baseURL: API_URL,
  timeout: 30000,
  headers: { 'Content-Type': 'application/json' },
});

api.interceptors.request.use((config) => {
  const token = useAuthStore.getState().adminToken;
  if (token) {
    config.headers['X-Admin-Token'] = token;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error?.response?.status === 401) useAuthStore.getState().logout();
    return Promise.reject(error);
  }
);

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      isAuthenticated: false,
      adminToken: null,
      license: null,
      licenses: [],
      devices: [],
      shifts: [],
      stats: null,
      isLoading: true,
      error: null,

      login: async (email: string, password: string, totpCode?: string) => {
        set({ error: null });
        try {
          const response = await api.post('/auth/login', { email, password, totp_code: totpCode || undefined });
          const token = response.data.access_token;
          set({ adminToken: token, isAuthenticated: true, isLoading: false });
          // Carrega dados iniciais
          await get().refreshAll();
        } catch (error: any) {
          set({ error: error.response?.data?.detail || error.response?.data?.error || 'E-mail ou senha inválidos', isLoading: false });
          throw error;
        }
      },

      logout: () => {
        const token = get().adminToken;
        if (token) void api.post('/auth/logout', undefined, { headers: { 'X-Admin-Token': token } }).catch(() => undefined);
        set({
          isAuthenticated: false,
          adminToken: null,
          license: null,
          licenses: [],
          devices: [],
          shifts: [],
          stats: null,
        });
      },

      fetchLicense: async () => {
        await get().fetchLicenses();
        set({ license: get().licenses[0] ?? null });
      },

      fetchLicenses: async () => {
        try {
          const response = await api.get('/admin/licenses', { params: { page: 1, page_size: 100 } });
          const licenses = extractItems<License>(response.data);
          set({ licenses, license: licenses[0] ?? null, error: null });
        } catch (error) {
          set({ error: apiError(error, 'Erro ao buscar licenças') });
        }
      },

      fetchDevices: async () => {
        try {
          const response = await api.get('/admin/devices', { params: { page: 1, page_size: 100 } });
          set({ devices: extractItems<Device>(response.data), error: null });
        } catch (error) {
          set({ error: apiError(error, 'Erro ao buscar dispositivos') });
        }
      },

      fetchShifts: async () => {
        try {
          const response = await api.get('/admin/shifts', { params: { page: 1, page_size: 100 } });
          set({ shifts: extractItems<Shift>(response.data), error: null });
        } catch (error) {
          set({ error: apiError(error, 'Erro ao buscar turnos') });
        }
      },

      fetchStats: async () => {
        try {
          const response = await api.get('/admin/stats');
          set({ stats: response.data?.data ?? response.data, error: null });
        } catch (error) {
          set({ error: apiError(error, 'Erro ao buscar estatísticas') });
        }
      },

      refreshAll: async () => {
        set({ isLoading: true });
        try {
          await Promise.all([get().fetchStats(), get().fetchLicenses(), get().fetchDevices(), get().fetchShifts()]);
        } finally {
          set({ isLoading: false });
        }
      },

      createLicense: async (data: CreateLicenseData) => {
        const response = await api.post('/admin/create-license', data);
        await Promise.all([get().fetchLicenses(), get().fetchStats()]);
        return response.data?.data ?? response.data;
      },

      startShift: async (hours: number) => {
        await api.post('/devices/start-shift', { hours });
        await Promise.all([get().fetchDevices(), get().fetchShifts(), get().fetchStats()]);
      },

      stopShift: async (reason: string) => {
        await api.post('/devices/stop-shift', { reason });
        await Promise.all([get().fetchDevices(), get().fetchShifts(), get().fetchStats()]);
      },
      rotateProxy: async (deviceId: number) => {
        await api.post(`/admin/devices/${deviceId}/rotate-proxy`);
        await get().fetchDevices();
      },

      deleteDevice: async (deviceId: number) => {
        await api.delete(`/admin/devices/${deviceId}`);
        await Promise.all([get().fetchDevices(), get().fetchStats()]);
      },
    }),
    {
      name: 'droidpulse-auth',
      storage: createJSONStorage(() => sessionStorage),
      partialize: (state) => ({
        adminToken: state.adminToken,
        isAuthenticated: state.isAuthenticated,
      }),
      onRehydrateStorage: () => (state) => {
        if (state) state.isLoading = false;
      },
    }
  )
);

export const useAuth = () => useAuthStore();