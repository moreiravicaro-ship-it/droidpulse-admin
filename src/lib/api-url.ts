// Padrão portátil: mesma origem. O servidor Next reescreve /api-proxy
// para DROIDPULSE_API_UPSTREAM_URL em runtime, sem rebuild por provedor.
export const API_URL = (process.env.NEXT_PUBLIC_API_URL || '/api-proxy').replace(/\/$/, '');
export const PUBLIC_SITE_URL = process.env.NEXT_PUBLIC_SITE_URL?.trim().replace(/\/$/, '') || '';
export const PUBLIC_APP_URL = process.env.NEXT_PUBLIC_APP_URL?.trim().replace(/\/$/, '') || '';
export const PUBLIC_ADMIN_URL = process.env.NEXT_PUBLIC_ADMIN_URL?.trim().replace(/\/$/, '') || '';

/**
 * Instruções de pagamento/suporte vindas do ambiente. Nada é inventado:
 * se a variável não estiver definida, a interface diz que ainda não foi
 * configurado em vez de exibir uma chave/contato fictício.
 */
// Pix nunca vai em variável pública: só pela API autenticada do pedido.
export const PIX_KEY = '';
export const PIX_INSTRUCTIONS = '';
export const SUPPORT_EMAIL = process.env.NEXT_PUBLIC_SUPPORT_EMAIL?.trim() || '';
export const SUPPORT_WHATSAPP = process.env.NEXT_PUBLIC_SUPPORT_WHATSAPP?.trim() || '';
