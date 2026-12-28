; DroidPulse - fonte do instalador Windows (Inno Setup 6).
;
; Como compilar (no Windows, a partir da raiz do repositorio):
;   powershell -ExecutionPolicy Bypass -File installer\build.ps1
; ou manualmente, apos preparar installer\payload\app (o build.ps1 faz isso):
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\windows\DroidPulse.iss
;
; O .exe gerado NAO embute segredos: o .env local e criado na maquina do
; usuario pelo Install-DroidPulse.ps1 (pos-instalacao), com valores
; aleatorios. Redroid/farm nao roda nativo no Windows - ver installer\README.md.

#define MyAppName "DroidPulse"
#define MyAppVersion "8.0.0"
#define MyAppPublisher "DroidPulse"
#define PayloadDir "..\payload\app"

[Setup]
AppId={{8F3A2C41-7B5E-4D2A-9C6F-1E4B8A0D3F57}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\DroidPulse
DefaultGroupName=DroidPulse
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
OutputDir=..\dist
OutputBaseFilename=DroidPulse-Setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=DroidPulse {#MyAppVersion}

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalhos na Area de Trabalho"; GroupDescription: "Atalhos:"

[Files]
; App (painel/API/compose) preparado pelo build.ps1 em installer\payload\app.
; .env real nunca entra no pacote: ele e gerado localmente na instalacao.
Source: "{#PayloadDir}\*"; DestDir: "{app}\app"; Excludes: ".env,.env.local,*.db"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "Install-DroidPulse.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "DroidPulse-Control.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "Uninstall-DroidPulse.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; DestName: "README-instalador.md"; Flags: ignoreversion

[Icons]
Name: "{group}\DroidPulse - Iniciar"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\DroidPulse-Control.ps1"" -Action Start -InstallDir ""{app}"""; WorkingDir: "{app}"
Name: "{group}\DroidPulse - Parar"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\DroidPulse-Control.ps1"" -Action Stop -InstallDir ""{app}"""; WorkingDir: "{app}"
Name: "{group}\DroidPulse - Status"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\DroidPulse-Control.ps1"" -Action Status -InstallDir ""{app}"""; WorkingDir: "{app}"
Name: "{group}\DroidPulse - Abrir Painel"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\DroidPulse-Control.ps1"" -Action Open -InstallDir ""{app}"""; WorkingDir: "{app}"
Name: "{group}\DroidPulse - Configurar (primeira vez)"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\Install-DroidPulse.ps1"" -InstallDir ""{app}"" -SourceDir ""{app}\app"" -SkipShortcuts"; WorkingDir: "{app}"
Name: "{autodesktop}\DroidPulse - Iniciar"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\DroidPulse-Control.ps1"" -Action Start -InstallDir ""{app}"""; WorkingDir: "{app}"; Tasks: desktopicon
Name: "{autodesktop}\DroidPulse - Abrir Painel"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\DroidPulse-Control.ps1"" -Action Open -InstallDir ""{app}"""; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
; Configuracao pos-instalacao: diagnostico, winget so com confirmacao,
; .env local com segredos aleatorios e subida da stack (simulated).
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\Install-DroidPulse.ps1"" -InstallDir ""{app}"" -SourceDir ""{app}\app"" -SkipShortcuts"; Description: "Configurar o DroidPulse agora (recomendado)"; Flags: postinstall skipifsilent waituntilterminated

[UninstallRun]
; Para os containers e preserva .env/volumes; quem apaga os arquivos
; instalados e o proprio desinstalador do Inno. Dados so somem se o
; usuario rodar Uninstall-DroidPulse.ps1 -RemoveData manualmente.
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\Uninstall-DroidPulse.ps1"" -InstallDir ""{app}"" -FromInno -Yes"; Flags: runhidden waituntilterminated; RunOnceId: "DroidPulseStopStack"

[Code]
function InitializeSetup(): Boolean;
var
  Version: TWindowsVersion;
begin
  Result := True;
  GetWindowsVersionEx(Version);
  if (Version.Major < 10) or ((Version.Major = 10) and (Version.Build < 19041)) then
  begin
    MsgBox('O DroidPulse pede Windows 10 2004 (build 19041) ou Windows 11, ' +
      'por causa do WSL2/Docker Desktop. A instalacao vai continuar, mas o ' +
      'diagnostico pos-instalacao deve apontar o problema.',
      mbInformation, MB_OK);
  end;
end;
