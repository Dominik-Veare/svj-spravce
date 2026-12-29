; Instalátor SVJ Správce (Inno Setup 6). Sestavuje ho .github/workflows/vydani.yml,
; ručně: build_exe.bat a potom ISCC.exe /DVerze=1.0.0 instalator\svj-spravce.iss
#ifndef Verze
  #define Verze "0.0.0"
#endif

[Setup]
AppId={{7B0B3C52-5C0E-4E0B-9C1D-2F6B4B1E8A41}
AppName=SVJ Správce
AppVersion={#Verze}
AppPublisher=SVJ Správce
VersionInfoVersion={#Verze}
DefaultDirName={localappdata}\Programs\SVJ Spravce
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
MinVersion=10.0
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
AppMutex=Local\SVJSpravceBezi
LicenseFile=..\LICENSE
SetupIconFile=..\backend\svj.ico
UninstallDisplayIcon={app}\SVJ-Spravce.exe
OutputDir=..\build\instalator
OutputBaseFilename=SVJ-Spravce-instalace-{#Verze}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "cs"; MessagesFile: "compiler:Languages\Czech.isl"

[Tasks]
Name: "plocha"; Description: "Vytvořit zástupce na ploše"

[InstallDelete]
; Při aktualizaci nesmí zůstat soubory staré verze
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\aplikace\SVJ-Spravce\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "instalovano.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENCE.txt"; Flags: ignoreversion

; Data uživatele. Odinstalace je nemaže, protože v nich mohou být soubory aplikace.
[Dirs]
Name: "{localappdata}\SVJ Spravce\data"; Flags: uninsneveruninstall

[Icons]
Name: "{autoprograms}\SVJ Správce\SVJ Správce"; Filename: "{app}\SVJ-Spravce.exe"
Name: "{autoprograms}\SVJ Správce\Složka s daty"; Filename: "{localappdata}\SVJ Spravce\data"
Name: "{autodesktop}\SVJ Správce"; Filename: "{app}\SVJ-Spravce.exe"; Tasks: plocha

[Run]
Filename: "{app}\SVJ-Spravce.exe"; Description: "Spustit SVJ Správce"; Flags: nowait postinstall skipifsilent
