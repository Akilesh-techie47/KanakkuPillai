; Preview template. Copy into the isolated stage's packaging directory.
; This test identity never upgrades an existing KanakkuPillai installation.
[Setup]
AppId={{4B287E1E-9C8F-5364-98FC-A652A3E16F84}
AppName=KanakkuPillai RC18 Early Access Private Test
AppVersion=3.3.0-rc18-windows-test
DefaultDirName={localappdata}\Programs\KanakkuPillai RC18 Early Access Private Test
DefaultGroupName=KanakkuPillai RC18 Early Access Private Test
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputDir=..\installer
OutputBaseFilename=KanakkuPillai-3.3.0-rc18-windows-test-test-Setup
SetupIconFile=..\source\inventory-system\assets\logo.ico
UninstallDisplayIcon={app}\KanakkuPillai.exe
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "..\dist\KanakkuPillai\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\KanakkuPillai RC18 Early Access Private Test"; Filename: "{app}\KanakkuPillai.exe"

; No automatic launch and no deletion of application data.
