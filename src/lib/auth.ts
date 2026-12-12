'use client';

import { create } from 'zustand';
import { persist } from 'zustand/middleware';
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
}

interface AuthState {
  isAuthenticated: boolean;
  adminToken: string | null;
  license: License | null;
  devices: Device[];
  shifts: Shift[];
  stats: AdminStats | null;
  isLoading: boolean;
  error: string | null;

  login: (token: string) => Promise<void>;
  logout: () => void;
  fetchLicense: () => Promise<void>;
  fetchDevices: () => Promise<void>;
  fetchShifts: () => Promise<void>;
  fetchStats: () => Promise<void>;
  createLicense: (data: CreateLicenseData) => Promise<License>;
  startShift: (hours: number) => Promise<void>;
  stopShift: (reason: string) => Promise<void>;
}

interface CreateLicenseData {
  client_email: string;
  max_devices: number;
  days_valid: number;
  city_target: string;
  base_lat: number;
  base_lon: number;
}

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

const api = axios.create({
  baseURL: API_URL,
  headers: { 'Content-Type': 'application/json' },
});

api.interceptors.request.use((config) => {
  const token = useAuthStore.getState().adminToken;
  if (token) {
    config.headers['X-Admin-Token'] = token;
  }
  return config;
});

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      isAuthenticated: false,
      adminToken: null,
      license: null,
      devices: [],
      shifts: [],
      stats: null,
      isLoading: true,
      error: null,

      login: async (token: string) => {
        set({ isLoading: true, error: null });
        try {
          // Verifica token fazendo uma request de teste
          await api.get('/admin/stats', { headers: { 'X-Admin-Token': token } });
          set({ adminToken: token, isAuthenticated: true, isLoading: false });
          // Carrega dados iniciais
          get().fetchStats();
          get().fetchDevices();
          get().fetchShifts();
        } catch (error: any) {
          set({ error: error.response?.data?.error || 'Token inválido', isLoading: false });
          throw error;
        }
      },

      logout: () => {
        set({
          isAuthenticated: false,
          adminToken: null,
          license: null,
          devices: [],
          shifts: [],
          stats: null,
        });
      },

      fetchLicense: async () => {
        try {
          const response = await api.get('/admin/licenses?page_size=1');
          if (response.data.items.length > 0) {
            set({ license: response.data.items[0] });
          }
        } catch (error) {
          console.error('Erro ao buscar licença:', error);
        }
      },

      fetchDevices: async () => {
        try {
          const response = await api.get('/admin/licenses');
          // Em produção, teria endpoint específico para devices
          // Por agora, mock
          set({ devices: [] });
        } catch (error) {
          console.error('Erro ao buscar dispositivos:', error);
        }
      },

      fetchShifts: async () => {
        try {
          // Mock por enquanto
          set({ shifts: [] });
        } catch (error) {
          console.error('Erro ao buscar turnos:', error);
        }
      },

      fetchStats: async () => {
        try {
          const response = await api.get('/admin/stats');
          set({ stats: response.data });
        } catch (error) {
          console.error('Erro ao buscar stats:', error);
        }
      },

      createLicense: async (data: CreateLicenseData) => {
        const response = await api.post('/admin/create-license', data);
        return response.data;
      },

      startShift: async (hours: number) => {
        await api.post('/devices/start-shift', { hours });
        get().fetchDevices();
        get().fetchShifts();
      },

      stopShift: async (reason: string) => {
        await api.post('/devices/stop-shift', { reason });
        get().fetchDevices();
        get().fetchShifts();
      },
    }),
    {
      name: 'droidpulse-auth',
      partialize: (state) => ({
        adminToken: state.adminToken,
        isAuthenticated: state.isAuthenticated,
      }),
    }
  )
);

export const useAuth = () => useAuthStore();