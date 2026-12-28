export const API_URL = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').replace(/\/$/, '');

/**
 * Instruções de pagamento/suporte vindas do ambiente. Nada é inventado:
 * se a variável não estiver definida, a interface diz que ainda não foi
 * configurado em vez de exibir uma chave/contato fictício.
 */
export const PIX_KEY = process.env.NEXT_PUBLIC_PIX_KEY?.trim() || '';
export const PIX_INSTRUCTIONS = process.env.NEXT_PUBLIC_PIX_INSTRUCTIONS?.trim() || '';
export const SUPPORT_EMAIL = process.env.NEXT_PUBLIC_SUPPORT_EMAIL?.trim() || '';
export const SUPPORT_WHATSAPP = process.env.NEXT_PUBLIC_SUPPORT_WHATSAPP?.trim() || '';
