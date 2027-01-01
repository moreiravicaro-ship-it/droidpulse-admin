import nextVitals from "eslint-config-next/core-web-vitals";

const eslintConfig = [
  ...nextVitals,
  {
    ignores: [".next/**", "node_modules/**", "out/**", "build/**", "next-env.d.ts"],
  },
  {
    // Regra nova do eslint-config-next 16: os efeitos atuais são fetch de
    // dados do portal (padrão legítimo aqui). Mantida como warning para
    // refatoração futura, sem bloquear o upgrade de segurança.
    rules: {
      "react-hooks/set-state-in-effect": "warn",
    },
  },
];

export default eslintConfig;
