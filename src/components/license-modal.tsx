'use client';

import { useState } from 'react';
import { X, Users, Smartphone, Calendar, MapPin, Loader2, CheckCircle, AlertCircle } from 'lucide-react';
import { useAuth } from '@/lib/auth';

interface LicenseModalProps {
  onClose: () => void;
  onSuccess: () => void;
}

export function LicenseModal({ onClose, onSuccess }: LicenseModalProps) {
  const { createLicense } = useAuth();
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const [createdLicense, setCreatedLicense] = useState<any>(null);

  const [formData, setFormData] = useState({
    client_email: '',
    max_devices: 2,
    days_valid: 30,
    city_target: 'SaoPaulo',
    base_lat: -23.550520,
    base_lon: -46.633308,
  });

  const cities = [
    { value: 'SaoPaulo', label: 'São Paulo, SP', lat: -23.550520, lon: -46.633308 },
    { value: 'RioDeJaneiro', label: 'Rio de Janeiro, RJ', lat: -22.906847, lon: -43.172896 },
    { value: 'Brasilia', label: 'Brasília, DF', lat: -15.7975, lon: -47.8825 },
    { value: 'Salvador', label: 'Salvador, BA', lat: -12.9714, lon: -38.5014 },
    { value: 'Fortaleza', label: 'Fortaleza, CE', lat: -3.7319, lon: -38.5267 },
    { value: 'BeloHorizonte', label: 'Belo Horizonte, MG', lat: -19.9167, lon: -43.9345 },
    { value: 'Manaus', label: 'Manaus, AM', lat: -3.1190, lon: -60.0217 },
    { value: 'Curitiba', label: 'Curitiba, PR', lat: -25.4284, lon: -49.2733 },
    { value: 'Recife', label: 'Recife, PE', lat: -8.0476, lon: -34.8770 },
    { value: 'PortoAlegre', label: 'Porto Alegre, RS', lat: -30.0346, lon: -51.2177 },
  ];

  const plans = [
    { devices: 2, name: 'Starter', price: 129, description: 'Autônomos / Criadores' },
    { devices: 5, name: 'Pro', price: 299, description: 'Gestores / Lojas' },
    { devices: 15, name: 'Agency', price: 799, description: 'Agências / QA Mobile' },
  ];

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setIsSubmitting(true);

    try {
      const license = await createLicense(formData);
      setCreatedLicense(license);
      setSuccess(true);
      setTimeout(() => {
        onSuccess();
        onClose();
      }, 3000);
    } catch (err: any) {
      setError(err.response?.data?.error || 'Erro ao criar licença');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleCityChange = (cityValue: string) => {
    const city = cities.find(c => c.value === cityValue);
    if (city) {
      setFormData(prev => ({
        ...prev,
        city_target: city.value,
        base_lat: city.lat,
        base_lon: city.lon,
      }));
    }
  };

  const handlePlanSelect = (devices: number) => {
    setFormData(prev => ({ ...prev, max_devices: devices }));
  };

  if (success && createdLicense) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80">
        <div className="bg-dark-800 rounded-2xl border border-dark-700 w-full max-w-md overflow-hidden animate-slide-up">
          <div className="p-8 text-center">
            <div className="mx-auto mb-6 w-16 h-16 bg-green-500/20 rounded-full flex items-center justify-center">
              <CheckCircle className="h-8 w-8 text-green-400" />
            </div>
            <h2 className="text-2xl font-bold text-white mb-2">Licença Criada!</h2>
            <p className="text-dark-400 mb-6">A licença foi provisionada com sucesso.</p>

            <div className="bg-dark-700/50 rounded-xl p-4 mb-6 text-left">
              <div className="space-y-2 text-sm">
                <div className="flex justify-between">
                  <span className="text-dark-400">Chave:</span>
                  <code className="text-green-400 font-mono">{createdLicense.license_key}</code>
                </div>
                <div className="flex justify-between">
                  <span className="text-dark-400">Email:</span>
                  <span className="text-white">{createdLicense.client_email}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-dark-400">Dispositivos:</span>
                  <span className="text-white">{createdLicense.max_devices}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-dark-400">Expira em:</span>
                  <span className="text-white">{createdLicense.days_valid} dias</span>
                </div>
              </div>
            </div>

            <button
              onClick={onClose}
              className="w-full px-6 py-3 bg-primary-600 hover:bg-primary-700 rounded-lg font-medium transition-colors"
            >
              Fechar
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80">
      <div className="bg-dark-800 rounded-2xl border border-dark-700 w-full max-w-lg max-h-[90vh] overflow-y-auto animate-slide-up">
        <div className="p-6 border-b border-dark-700 flex items-center justify-between">
          <h2 className="text-xl font-bold text-white">Nova Licença</h2>
          <button
            onClick={onClose}
            disabled={isSubmitting}
            className="p-2 rounded-lg hover:bg-dark-700 text-dark-400 hover:text-white transition-colors"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-6">
          {error && (
            <div className="flex items-center gap-2 p-3 bg-red-500/20 border border-red-500/30 rounded-lg text-red-400 text-sm">
              <AlertCircle className="h-4 w-4 flex-shrink-0" />
              {error}
            </div>
          )}

          {/* Plan Selection */}
          <div>
            <label className="block text-sm font-medium text-dark-300 mb-3">Plano</label>
            <div className="grid grid-cols-3 gap-3">
              {plans.map(plan => (
                <button
                  key={plan.devices}
                  type="button"
                  onClick={() => handlePlanSelect(plan.devices)}
                  className={`p-4 rounded-xl border-2 transition-all ${
                    formData.max_devices === plan.devices
                      ? 'border-primary-500 bg-primary-500/10'
                      : 'border-dark-600 hover:border-dark-500'
                  }`}
                >
                  <div className="text-center">
                    <p className="font-semibold text-white">{plan.name}</p>
                    <p className="text-2xl font-bold text-yellow-400">R$ {plan.price}</p>
                    <p className="text-xs text-dark-400">/mês</p>
                  </div>
                  <div className="mt-2 text-center text-sm text-dark-400">{plan.description}</div>
                  <div className="mt-2 text-center text-sm">
                    <span className="px-2 py-1 bg-dark-700 rounded">{plan.devices} dispositivos</span>
                  </div>
                </button>
              ))}
            </div>
          </div>

          {/* Email */}
          <div>
            <label htmlFor="email" className="block text-sm font-medium text-dark-300 mb-2">
              Email do Cliente <span className="text-red-400">*</span>
            </label>
            <input
              id="email"
              type="email"
              required
              value={formData.client_email}
              onChange={(e) => setFormData(prev => ({ ...prev, client_email: e.target.value }))}
              placeholder="cliente@exemplo.com"
              className="w-full px-4 py-3 bg-dark-700 border border-dark-600 rounded-lg text-white placeholder-dark-400 focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
            />
          </div>

          {/* Validity */}
          <div>
            <label htmlFor="days" className="block text-sm font-medium text-dark-300 mb-2">
              Validade (dias) <span className="text-red-400">*</span>
            </label>
            <select
              id="days"
              value={formData.days_valid}
              onChange={(e) => setFormData(prev => ({ ...prev, days_valid: parseInt(e.target.value) }))}
              className="w-full px-4 py-3 bg-dark-700 border border-dark-600 rounded-lg text-white focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
            >
              <option value={30}>30 dias (1 mês)</option>
              <option value={60}>60 dias (2 meses)</option>
              <option value={90}>90 dias (3 meses)</option>
              <option value={180}>180 dias (6 meses)</option>
              <option value={365}>365 dias (1 ano)</option>
            </select>
          </div>

          {/* City */}
          <div>
            <label htmlFor="city" className="block text-sm font-medium text-dark-300 mb-2">
              Cidade Alvo <span className="text-red-400">*</span>
            </label>
            <div className="relative">
              <select
                id="city"
                value={formData.city_target}
                onChange={(e) => handleCityChange(e.target.value)}
                className="w-full px-4 py-3 bg-dark-700 border border-dark-600 rounded-lg text-white focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500 appearance-none pr-10"
              >
                {cities.map(city => (
                  <option key={city.value} value={city.value}>{city.label}</option>
                ))}
              </select>
              <MapPin className="absolute right-3 top-1/2 -translate-y-1/2 text-dark-400 h-5 w-5 pointer-events-none" />
            </div>
          </div>

          {/* Coordinates (read-only) */}
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-dark-300 mb-2">Latitude</label>
              <input
                type="text"
                value={formData.base_lat.toFixed(6)}
                readOnly
                className="w-full px-4 py-3 bg-dark-700 border border-dark-600 rounded-lg text-dark-400"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-dark-300 mb-2">Longitude</label>
              <input
                type="text"
                value={formData.base_lon.toFixed(6)}
                readOnly
                className="w-full px-4 py-3 bg-dark-700 border border-dark-600 rounded-lg text-dark-400"
              />
            </div>
          </div>

          {/* Submit */}
          <div className="pt-4">
            <button
              type="submit"
              disabled={isSubmitting || !formData.client_email}
              className="w-full px-6 py-3 bg-primary-600 hover:bg-primary-700 disabled:bg-dark-600 disabled:cursor-not-allowed rounded-lg font-medium transition-colors flex items-center justify-center gap-2"
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="h-5 w-5 animate-spin" />
                  Criando...
                </>
              ) : (
                <>
                  <Users className="h-5 w-5" />
                  <Smartphone className="h-5 w-5" />
                  Criar Licença
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}