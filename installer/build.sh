#!/usr/bin/env bash
# DroidPulse — build do pacote do instalador a partir do Linux.
#
# O que dá para fazer no Linux:
#   - validar a sintaxe dos scripts shell (bash -n);
#   - gerar installer/MANIFEST.sha256 (checksums das fontes do instalador);
#   - gerar installer/dist/droidpulse-installer-8.0.0.tar.gz + SHA256SUMS.txt.
#
# O que NÃO dá: compilar o .exe do Windows (Inno Setup é ferramenta Windows).
# Este script não finge binário: ele imprime o comando exato para compilar
# no Windows. Uso: ./build.sh [--check]
set -euo pipefail

INSTALLER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VERSION="8.0.0"
CHECK_ONLY=0
[ "${1:-}" = "--check" ] && CHECK_ONLY=1

echo "== Validando sintaxe shell =="
for script in "$INSTALLER_DIR"/linux/*.sh "$INSTALLER_DIR"/build.sh; do
  bash -n "$script"
  echo "  OK: ${script#"$INSTALLER_DIR"/}"
done
if command -v shellcheck >/dev/null 2>&1; then
  shellcheck "$INSTALLER_DIR"/linux/*.sh "$INSTALLER_DIR"/build.sh
  echo "  shellcheck: sem apontamentos"
else
  echo "  (shellcheck não instalado; só bash -n)"
fi

# Arquivos-fonte do instalador que entram no manifest/pacote.
mapfile -t SOURCE_FILES < <(
  cd "$INSTALLER_DIR" && find . -type f \
    ! -path './dist/*' ! -path './payload/*' ! -name 'MANIFEST.sha256' \
    | sed 's|^\./||' | sort
)

echo "== Gerando MANIFEST.sha256 =="
if [ "$CHECK_ONLY" -eq 1 ]; then
  ( cd "$INSTALLER_DIR" && sha256sum -c MANIFEST.sha256 )
else
  ( cd "$INSTALLER_DIR" && sha256sum "${SOURCE_FILES[@]}" > MANIFEST.sha256 )
  cat "$INSTALLER_DIR/MANIFEST.sha256"
fi

if [ "$CHECK_ONLY" -eq 0 ]; then
  echo "== Gerando pacote-fonte =="
  mkdir -p "$INSTALLER_DIR/dist"
  TARBALL="$INSTALLER_DIR/dist/droidpulse-installer-$VERSION.tar.gz"
  # Trava: .env real nunca entra no pacote.
  if (cd "$INSTALLER_DIR" && printf '%s\n' "${SOURCE_FILES[@]}" | grep -qx '.env'); then
    echo "ERRO: .env na lista do pacote; abortando." >&2
    exit 1
  fi
  ( cd "$INSTALLER_DIR" && tar czf "$TARBALL" "${SOURCE_FILES[@]}" MANIFEST.sha256 )
  ( cd "$INSTALLER_DIR/dist" && sha256sum "$(basename "$TARBALL")" > SHA256SUMS.txt )
  echo "  Gerado: $TARBALL"
  echo "  Checksums: $INSTALLER_DIR/dist/SHA256SUMS.txt"
  cat "$INSTALLER_DIR/dist/SHA256SUMS.txt"
fi

echo ""
echo "== Instalador Windows (.exe) =="
echo "Não compilável neste Linux (Inno Setup é Windows). Fonte pronta em"
echo "installer/windows/DroidPulse.iss. No Windows, na raiz do repo:"
echo "  winget install --id JRSoftware.InnoSetup --exact"
echo "  powershell -ExecutionPolicy Bypass -File installer\\build.ps1"
echo "Isso gera installer\\dist\\DroidPulse-Setup-$VERSION.exe + SHA256SUMS.txt."
