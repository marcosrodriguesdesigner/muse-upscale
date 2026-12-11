; ============================================================
;  MUSE UPSCALE — instalador para Windows (Inno Setup 6)
;  ------------------------------------------------------
;  Empacota o build one-folder do PyInstaller (dist\MUSE_UPSCALE)
;  em um instalador autossuficiente: nao precisa de Python, nem
;  de ffmpeg, nem de CUDA Toolkit, nem de internet.
;
;  O que ja vem dentro do instalador:
;    - MUSE_UPSCALE.exe (+ _internal com Python/ONNX Runtime)
;    - ffmpeg.exe e ffprobe.exe
;    - modelo Real-ESRGAN (realesr-general-x4v3.onnx)
;    - runtimes CUDA 12/13 e cuDNN 9 (so precisa do driver NVIDIA)
;
;  Compilar:  duplo clique em build_installer.bat
;             ou:  ISCC.exe MUSE_UPSCALE.iss
; ============================================================

#define MyAppName        "MUSE UPSCALE"
#define MyAppVersion     "1.0.0"
#define MyAppExeName     "MUSE_UPSCALE.exe"
#define MyAppPublisher   "MUSE UPSCALE"
#define MyAppId          "{{4E9B7C21-5A3D-4F18-9C62-8D1E7A4B3F55}"
#define MyAppMutex       "MUSEUPSCALE_SETUP_MUTEX"

; Payload empacotado (relativo a esta pasta .iss)
#define AppSourceDir     "..\dist\MUSE_UPSCALE"

[Setup]
AppId={#MyAppId}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppComments=Instalador autossuficiente: inclui ffmpeg, modelo Real-ESRGAN e runtimes CUDA/cuDNN. Nao precisa de Python nem de CUDA Toolkit.
DefaultDirName={autopf}\MUSE_UPSCALE
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\..
OutputBaseFilename=MUSE_UPSCALE_Setup_{#MyAppVersion}
SetupIconFile=MUSE_UPSCALE.ico
UninstallDisplayIcon={app}\MUSE_UPSCALE.ico
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
WizardImageFile=banner.bmp
WizardSmallImageFile=top.bmp
MinVersion=10.0
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
CloseApplications=yes
RestartApplications=no
AllowNoIcons=yes
ShowLanguageDialog=no
VersionInfoVersion={#MyAppVersion}
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} — Upscale de video 4K 9:16 com Real-ESRGAN
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
brazilianportuguese.CreateDesktopIcon=Criar atalho na Area de Trabalho
brazilianportuguese.LaunchProgram=Iniciar o MUSE UPSCALE
brazilianportuguese.LaunchApp=Executar o {#MyAppName}
brazilianportuguese.InstallFinished=MUSE UPSCALE instalado com sucesso.%n%nO programa esta em:%n{app}%n%nPara gerar um video 4K:%n1. Clique no atalho "MUSE UPSCALE" na Area de Trabalho ou no menu Iniciar.%n2. Escolha "Escolher video..." ou "Escolher pasta..."%n3. Clique em "Testar 1 frame" para medir a velocidade.%n4. Clique em "Iniciar upscale".%n%nA saida vai para <pasta do video>\MUSE_UPSCALE_4K.%n%nO modo GPU exige uma GPU NVIDIA com driver atualizado.%nO modo CPU funciona em qualquer PC, mas e bem mais lento.
english.CreateDesktopIcon=Create a desktop shortcut
english.LaunchProgram=Launch MUSE UPSCALE
english.LaunchApp=Run {#MyAppName}
english.InstallFinished=MUSE UPSCALE was installed successfully.%n%nThe program is located at:%n{app}%n%nTo upscale a video to 4K:%n1. Launch MUSE UPSCALE from the Start Menu.%n2. Choose a video file or a folder.%n3. Click "Test 1 frame" to measure the speed.%n4. Click "Start upscale".%n%nGPU mode requires an NVIDIA GPU with an up-to-date driver.%nCPU mode works on any PC, but is much slower.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "Atalhos adicionais:"

[Files]
; Payload principal: o build one-folder inteiro do PyInstaller.
; (os __pycache__ sao ignorados: nao sao usados por um app congelado)
Source: "{#AppSourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__\*"
; Icone e LEIAME do programa
Source: "MUSE_UPSCALE.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "LEIAME.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "COMO_OBTER_DLSS5.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\corrigir_miniaturas.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\corrigir_miniaturas.ps1"; DestDir: "{app}"; Flags: ignoreversion

[Dirs]
; O app pode gravar em models\ (baixa/valida o modelo Real-ESRGAN)
Name: "{app}\models"; Permissions: users-modify

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\MUSE_UPSCALE.ico"; Comment: "Upscale de video para 4K 9:16 com Real-ESRGAN"
Name: "{group}\Desinstalar {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\MUSE_UPSCALE.ico"; Comment: "Upscale de video para 4K 9:16 com Real-ESRGAN"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram}"; Flags: nowait postinstall skipifsilent

[Code]
// ---------------------------------------------------------------
//  Funcoes auxiliares
// ---------------------------------------------------------------

// Extrai o enesimo campo separado por ponto (1 = primeiro).
function NthField(const S: String; N: Integer): String;
var
  I, Count, Start: Integer;
begin
  Result := '';
  Count := 0;
  Start := 1;
  for I := 1 to Length(S) + 1 do
  begin
    if (I = Length(S) + 1) or (S[I] = '.') then
    begin
      Inc(Count);
      if Count = N then
      begin
        Result := Copy(S, Start, I - Start);
        Exit;
      end;
      Start := I + 1;
    end;
  end;
end;

// Converte so os digitos de uma string em numero (seguro para Pascal Script).
function ToIntSafe(const S: String): Integer;
var
  I, V: Integer;
begin
  V := 0;
  for I := 1 to Length(S) do
    if (S[I] >= '0') and (S[I] <= '9') then
      V := V * 10 + (Ord(S[I]) - Ord('0'));
  Result := V;
end;

// Versao do driver NVIDIA instalada (ex.: "32.0.16.1714").
function NvidiaDriverVersion(out Ver: String): Boolean;
begin
  Result := RegQueryStringValue(HKLM,
    'SOFTWARE\NVIDIA Corporation\Driver\Version', 'DriverVersion', Ver);
end;

// ---------------------------------------------------------------
//  Verificacoes antes da instalacao
// ---------------------------------------------------------------
// Aviso sobre driver NVIDIA antigo (o modo GPU usa CUDA 13, que
// exige driver r580 ou mais novo; o modo CPU funciona sempre).
// SuppressibleMsgBox nao trava a instalacao silenciosa: em modo
// silencioso ele assume a resposta padrao (Sim = continuar).
function InitializeSetup(): Boolean;
var
  Ver, Branch: String;
begin
  Result := True;
  if NvidiaDriverVersion(Ver) then
  begin
    Branch := NthField(Ver, 3);
    if (Branch <> '') and (ToIntSafe(Branch) < 15) then
    begin
      if SuppressibleMsgBox('O driver NVIDIA instalado (' + Ver + ') pode ser antigo demais para o' + #13#10 +
                'modo GPU (que usa CUDA 13 e precisa do driver r580+).' + #13#10#13#10 +
                'Recomendacao: atualize o driver NVIDIA antes de usar o modo GPU.' + #13#10#13#10 +
                'O modo CPU funciona em qualquer PC, mas e bem mais lento.' + #13#10#13#10 +
                'Deseja continuar a instalacao mesmo assim?',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON1, IDYES) = IDNO then
        Result := False;
    end;
  end;
end;

// Roda depois que a pasta de destino foi escolhida (tambem em modo
// silencioso). Aqui {app} ja existe.
// Devolve uma string vazia para seguir; texto nao vazio aborta a
// instalacao mostrando a mensagem.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  SourceRoot, AppDir: String;
begin
  NeedsRestart := False;
  Result := '';

  // Impede instalar por cima da pasta de origem (copia recursiva).
  SourceRoot := ExpandConstant('{src}\..\dist\MUSE_UPSCALE');
  AppDir := ExpandConstant('{app}');
  while (Length(AppDir) > 3) and (AppDir[Length(AppDir)] = '\') do
    Delete(AppDir, Length(AppDir), 1);
  while (Length(SourceRoot) > 3) and (SourceRoot[Length(SourceRoot)] = '\') do
    Delete(SourceRoot, Length(SourceRoot), 1);

  if CompareText(AppDir, SourceRoot) = 0 then
    Result := 'Nao e possivel instalar o MUSE UPSCALE na propria pasta de origem:' + #13#10 +
              SourceRoot + #13#10#13#10 +
              'Escolha outro local de instalacao.';
end;

// ---------------------------------------------------------------
//  Pagina de conclusao personalizada
// ---------------------------------------------------------------
procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    WizardForm.FinishedLabel.Caption := CustomMessage('InstallFinished');
  end;
end;
