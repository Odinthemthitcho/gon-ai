; Inno Setup 6 Script — Bộ cài đặt GỌN AI trên Windows (không yêu cầu quyền Administrator)

#define MyAppName "GỌN AI"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "GonAI Studio"
#define MyAppExeName "GonAI.exe"

[Setup]
AppId={{8D62A2A4-4F9C-4E1A-93D8-2B7F94E61C10}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\GonAI
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
PrivilegesRequired=lowest
OutputDir=..\dist\installer
OutputBaseFilename=GonAI_Setup_{#MyAppVersion}
SetupIconFile=gon_ai.ico
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Tạo biểu tượng GỌN AI trên màn hình Desktop"; GroupDescription: "Tùy chọn bổ sung:"

[Files]
Source: "..\dist\GonAI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Gỡ cài đặt {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Khởi chạy {#MyAppName} ngay sau khi cài đặt"; Flags: nowait postinstall skipifsilent
