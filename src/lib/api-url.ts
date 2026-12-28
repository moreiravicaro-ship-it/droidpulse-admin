export const API_URL = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').replace(/\/$/, '');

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
