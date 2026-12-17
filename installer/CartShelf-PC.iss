; CartShelf PC installer (Inno Setup 6), 2026-11-22. Packs dist\CartShelf-PC (python tools\make_pc.py), the folder
; make_pc --scan and tools\dev\privacy_gate --build check: gate THAT folder, the gate can't see inside the setup's LZMA.
;   "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" installer\CartShelf-PC.iss   -> dist\installer\CartShelf-PC-Setup-<version>.exe
; (another staged folder: /DSrc=...)
;
; Per-user (no admin prompt), %LOCALAPPDATA%\Programs\CartShelf. Start menu shortcut; desktop shortcut optional and
; NOT ticked. "Start CartShelf when Windows starts" is NEVER set here (no [Registry] entry, no task): only the user
; can switch it on, in CartShelf (cartshelf\pc\autostart.py). The uninstaller removes that Run value if it exists,
; and ASKS before removing the user's settings in %APPDATA%\CartShelf (and %APPDATA%\RetroShelf, the folder from before the rename,
; when it is there: CartShelf copies it once and leaves it; cartshelf\pc\data_move.py), a silent uninstall keeps them. Yes removes only
; the files named in OwnFiles and the caches in OwnCaches below, never a folder as a whole: %APPDATA%\CartShelf\roms is the
; PC build's default ROM folder, and saves, labels, box art and the user's own pictures lie beside the settings
; (2026-11-24: until 0.8.6 Yes deleted the whole folder). tests\test_uninstall_list.py.
;
; The rename (2026-11-28): the AppId is unchanged, so an install from before it is upgraded in its own folder (Inno keeps
; it). Only then (UpgradingOld) its program file and the shortcuts it made are removed, and a "Start with Windows"
; value the user had switched on is pointed at CartShelf.exe. Settings stay where they are.
;
; /DTestAppData=<scratch folder> (trying the uninstall only, never handed out): another AppId, installs into
; <scratch>\app, no shortcuts, no registry; looks only at <scratch>\Roaming and <scratch>\Local instead of the user's
; folders. Its uninstaller answers the questions itself with /Answer=yes or /Answer=no (also silently).

#define AppName "CartShelf"
; /DPreview (screenshots of the wizard pages only): different AppId, not uninstallable, installs one file into a
; temp folder, no shortcuts. Never for a build that is handed out.
#ifndef AppVersion
  #define AppVersion "0.9.9"
#endif
#ifndef Src
  #define Src "..\dist\CartShelf-PC"
#endif
; pictures drawn in code by tools\make_installer_art.py (run it before compiling): wood, our logo, "CartShelf" carts
; The Scrape Helper (python tools\make_scrape_helper.py -> dist\ScrapeHelper) is an optional component, ticked by
; default: its own subfolder {app}\ScrapeHelper and Start-menu shortcut. It has no ffmpeg of its own here: it finds
; CartShelf's bundled LGPL ffmpeg in {app}\ffmpeg (scrapehelper/formatter.find_ffmpeg), which keeps the one licence
; and source notice. Without dist\ScrapeHelper the component is left out (CartShelf alone).
; Already installed (the same version) without the helper: a page first offers to add ONLY the Scrape Helper
; (CartShelf's own files, folder, shortcuts and options stay as they are; only {app}\ScrapeHelper is copied). CartShelf
; PC's "Open Scrape Helper" row sends people here (cartshelf\pc\helper_link.py). Another installed version: the
; usual pages, the helper ticked, so the Apps list never names a version the files aren't. tests\test_open_helper.py.
; /DHelperDir=<folder> packs another folder (a build uses dist\helper-for-installer, so the owner's own
; dist\ScrapeHelper is never overwritten)
#ifndef HelperDir
  #define HelperDir "..\dist\ScrapeHelper"
#endif
; /DUninstDir=<folder> (the signed release build only, .github/workflows/build-windows.yml): the uninstaller is signed
; outside Inno (SignPath). The first compile leaves an unsigned uninst-*.e32 in that folder; once it is signed there, the
; next compile puts that signed uninstaller into the setup. Without UninstDir nothing changes (unsigned, as before).
#ifdef UninstDir
  #define SignedUninst
#endif
#if DirExists(HelperDir) || defined(Preview)
  #define WithHelper
#endif
#define Art "..\dist\installer-art"
#define Icon Art + "\cartshelf.ico"

[Setup]
#ifdef Preview
AppId={{9C1D7A42-3B5E-4F0A-8D61-7E2F4B9A1CFF}
Uninstallable=no
DefaultDirName={tmp}\CartShelf-preview
#else
#ifdef TestAppData
AppId={{9C1D7A42-3B5E-4F0A-8D61-7E2F4B9A1CEE}
DefaultDirName={#TestAppData}\app
CreateUninstallRegKey=no
UsePreviousAppDir=no
#else
AppId={{9C1D7A42-3B5E-4F0A-8D61-7E2F4B9A1C30}
#endif
#endif
AppName={#AppName}
AppVersion={#AppVersion}
#ifdef SignedUninst
SignedUninstaller=yes
SignedUninstallerDir={#UninstDir}
#endif
AppPublisher=CartShelf
#if !defined(Preview) && !defined(TestAppData)
DefaultDirName={localappdata}\Programs\{#AppName}
#endif
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableWelcomePage=no
#ifdef TestAppData
OutputDir={#TestAppData}
OutputBaseFilename=CartShelf-uninstall-test
#else
OutputDir=..\dist\installer
OutputBaseFilename=CartShelf-PC-Setup-{#AppVersion}
#endif
Compression=lzma2/max
SolidCompression=yes
; Inno 6.6+'s own dark wizard (buttons, progress bar, lists, scrollbars, title bar all dark; native controls, so the
; keyboard and screen readers work as usual). Our colours and pictures go on top of it. Needs Inno Setup 6.6 or newer.
WizardStyle=modern dark
WizardBackColor=#18181e
WizardBackColorDynamicDark=#18181e
WizardImageBackColor=#18181e
WizardImageBackColorDynamicDark=#18181e
WizardSmallImageBackColor=#18181e
WizardSmallImageBackColorDynamicDark=#18181e
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\CartShelf.exe
#if FileExists(Icon)
SetupIconFile={#Icon}
#endif
#if FileExists(Art + "\wizard-164.bmp")
WizardImageFile={#Art}\wizard-164.bmp,{#Art}\wizard-328.bmp
WizardSmallImageFile={#Art}\small-55.bmp,{#Art}\small-110.bmp
WizardImageFileDynamicDark={#Art}\wizard-164.bmp,{#Art}\wizard-328.bmp
WizardSmallImageFileDynamicDark={#Art}\small-55.bmp,{#Art}\small-110.bmp
#endif

#ifdef WithHelper
[Types]
Name: "full"; Description: "CartShelf and the Scrape Helper"
Name: "compact"; Description: "CartShelf only"
Name: "custom"; Description: "Choose"; Flags: iscustom

[Components]
Name: "main"; Description: "CartShelf"; Types: full compact custom; Flags: fixed
Name: "helper"; Description: "Scrape Helper: cart pictures and video previews for CartShelf"; Types: full

#endif
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[InstallDelete]
#if !defined(Preview) && !defined(TestAppData)
; OLD-NAME: what an install from before the rename made, removed only when one is being upgraded
Type: files; Name: "{app}\RetroShelf.exe"; Check: UpgradingOld
Type: files; Name: "{autoprograms}\RetroShelf.lnk"; Check: UpgradingOld
Type: files; Name: "{autoprograms}\RetroShelf README.lnk"; Check: UpgradingOld
Type: files; Name: "{autoprograms}\RetroShelf Scrape Helper.lnk"; Check: UpgradingOld
Type: files; Name: "{autodesktop}\RetroShelf.lnk"; Check: UpgradingOld
#endif

[Files]
#ifdef Preview
Source: "{#Src}\README.txt"; DestDir: "{app}"; Flags: ignoreversion
#else
Source: "{#Src}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Check: not HelperOnly
#endif
#ifdef WithHelper
#ifdef Preview
Source: "{#Src}\README.txt"; DestDir: "{app}\ScrapeHelper"; Components: helper; Flags: ignoreversion
#else
Source: "{#HelperDir}\*"; DestDir: "{app}\ScrapeHelper"; Excludes: "\ffmpeg\*"; Components: helper; Flags: ignoreversion recursesubdirs createallsubdirs
#endif
#endif

[Icons]
#if !defined(Preview) && !defined(TestAppData)
Name: "{autoprograms}\CartShelf"; Filename: "{app}\CartShelf.exe"; Check: not HelperOnly
Name: "{autoprograms}\CartShelf README"; Filename: "{app}\README.txt"; Check: not HelperOnly
Name: "{autodesktop}\CartShelf"; Filename: "{app}\CartShelf.exe"; Tasks: desktopicon; Check: not HelperOnly
#ifdef WithHelper
Name: "{autoprograms}\CartShelf Scrape Helper"; Filename: "{app}\ScrapeHelper\ScrapeHelper.exe"; Components: helper
#endif
#endif

[Messages]
WelcomeLabel1=Welcome to CartShelf
WelcomeLabel2=CartShelf puts your games on a shelf as cartridges and discs: your Steam, Epic and Minecraft games and the emulator games already on this PC.%n%nNo games, BIOS or keys are included: it only uses what you already have.%n%nIt installs just for you (no administrator needed).
FinishedHeadingLabel=CartShelf is ready
FinishedLabelNoIcons=CartShelf is installed. You'll find it in the Start menu.%n%nTip: press F11 to switch between a window and full screen.
FinishedLabel=CartShelf is installed. You'll find it in the Start menu.%n%nTip: press F11 to switch between a window and full screen.

[Run]
#ifdef Preview
; keeps the progress page up for a few seconds so it can be photographed
Filename: "{cmd}"; Parameters: "/c ping -n 8 127.0.0.1 >nul"; Flags: runhidden waituntilterminated
#endif
; ticked: start CartShelf; unticked: the README. Never a start-with-Windows option (see the top of this file).
Filename: "{app}\CartShelf.exe"; Description: "Start CartShelf"; Flags: postinstall nowait skipifsilent
Filename: "{app}\README.txt"; Description: "Read the README"; Flags: postinstall shellexec skipifsilent unchecked
#if defined(WithHelper) && !defined(Preview)
Filename: "{app}\ScrapeHelper\ScrapeHelper.exe"; Description: "Open the Scrape Helper now"; Components: helper; Flags: postinstall nowait skipifsilent unchecked
#endif

; No [UninstallDelete]: it can only delete unasked. Everything outside the program's own folder is in CurUninstallStepChanged.

[Code]

// ---- CartShelf's look on top of Inno's dark wizard (owner picked "B" + full dark, 2026-11-22) -------------------
// WizardStyle=modern dark does the buttons, progress bar, lists and scrollbars. Here: amber page titles and the
// step chips (StyleElements := [] lets our colours through the theme). Colours are Delphi BGR. Under a Windows
// high-contrast theme our extra colours and chips are not applied (the theme's own text colours stay).
const
  cBg = $1E1818;      // #18181e
  cPanel = $2A201E;   // #1e202a
  cField = $362C2A;   // #2a2c36
  cFg = $E2ECF0;      // #f0ece2
  cDim = $A09896;     // #9698a0
  cAmber = $50BAF0;   // #f0ba50

type
  THighContrast = record
    cbSize: Cardinal;
    dwFlags: Cardinal;
    lpszDefaultScheme: Cardinal;
  end;

function SystemParametersInfoW(Action, Param: Cardinal; var HC: THighContrast; WinIni: Cardinal): Boolean;
  external 'SystemParametersInfoW@user32.dll stdcall';

function DwmSetWindowAttribute(Wnd: HWND; Attr: Cardinal; var Value: Cardinal; Size: Cardinal): Longint;
  external 'DwmSetWindowAttribute@dwmapi.dll stdcall delayload';

var
  Dark: Boolean;
  Chips: array[0..2] of TNewStaticText;
  HelperPage: TInputOptionWizardPage;
  HelperOnlyChosen: Boolean;
  InstalledDir: String;

// ---- "Add the Scrape Helper only" (owner, 2026-11-25) ---------------------------------------------------------------
// Offered when this same version of CartShelf is installed for this user and its ScrapeHelper folder isn't there.
function HelperOnly: Boolean;
begin
  Result := HelperOnlyChosen;
end;

// ---- upgrading an install from before the rename (same AppId) ------------------------------------------------------
// True when this user's installed copy is one from before it: its folder holds the old program. Asked before Setup
// removes that file, and the answer is kept.
var
  OldAsked, OldFound: Boolean;

function UpgradingOld: Boolean;
#if !defined(Preview) && !defined(TestAppData)
var Key, Dir: String;
begin
  if not OldAsked then
  begin
    OldAsked := True;
    Key := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{9C1D7A42-3B5E-4F0A-8D61-7E2F4B9A1C30}_is1';
    OldFound := RegQueryStringValue(HKEY_CURRENT_USER, Key, 'InstallLocation', Dir) and
                FileExists(AddBackslash(Dir) + 'RetroShelf.exe');   // OLD-NAME
  end;
  Result := OldFound and not HelperOnly;
end;
#else
begin
  Result := False;
end;
#endif

// "Start with Windows" was on in the old install: its value names the old program, which is gone now. Only that path is
// changed, never a value the user didn't have (the value's name is cartshelf\pc\autostart.py's).
procedure MoveAutostart;
var Value, OldExe: String;
begin
  if not UpgradingOld then Exit;
  OldExe := ExpandConstant('{app}\RetroShelf.exe');   // OLD-NAME
  // the value's name before the rename (OLD-NAME): it becomes 'CartShelf' (autostart.VALUE), as CartShelf's own first start does too
  if RegQueryStringValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'RetroShelf', Value) then  // OLD-NAME
    if Pos(Lowercase(OldExe), Lowercase(Value)) > 0 then
    begin
      RegWriteStringValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'CartShelf',
                          '"' + ExpandConstant('{app}\CartShelf.exe') + '"');
#ifndef TestAppData
      RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'RetroShelf');  // OLD-NAME
#endif
    end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then UpgradingOld;        // (asked before [InstallDelete] removes the old program)
  if CurStep = ssPostInstall then MoveAutostart;
end;

function HelperMissingFromSameVersion: Boolean;
#if defined(WithHelper) && !defined(Preview) && !defined(TestAppData)
var Key, Version: String;
begin
  Result := False;
  Key := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{9C1D7A42-3B5E-4F0A-8D61-7E2F4B9A1C30}_is1';
  if RegQueryStringValue(HKEY_CURRENT_USER, Key, 'DisplayVersion', Version) and
     RegQueryStringValue(HKEY_CURRENT_USER, Key, 'InstallLocation', InstalledDir) and
     (Version = '{#AppVersion}') and FileExists(AddBackslash(InstalledDir) + 'CartShelf.exe') then
    Result := not FileExists(AddBackslash(InstalledDir) + 'ScrapeHelper\ScrapeHelper.exe');
end;
#else
begin
  Result := False;
end;
#endif

procedure AddHelperPage;
begin
  HelperOnlyChosen := False;
  if not HelperMissingFromSameVersion then Exit;
  HelperPage := CreateInputOptionPage(wpWelcome, 'Scrape Helper',
    'CartShelf {#AppVersion} is already on this PC, without the Scrape Helper.',
    'What should this setup do?', True, False);
  HelperPage.Add('Add the Scrape Helper only (CartShelf stays as it is)');
  HelperPage.Add('Install CartShelf again, with the Scrape Helper');
  HelperPage.Values[0] := True;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (HelperPage <> nil) and (CurPageID = HelperPage.ID) then
  begin
    HelperOnlyChosen := HelperPage.Values[0];
    if HelperOnlyChosen then
      WizardForm.DirEdit.Text := InstalledDir;     // its own folder, whatever the folder page would say
#ifdef WithHelper
    WizardSelectComponents('helper');
#endif
  end;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := HelperOnlyChosen and ((PageID = wpSelectDir) or (PageID = wpSelectComponents) or (PageID = wpSelectTasks));
end;

function IsHighContrast: Boolean;
var HC: THighContrast;
begin
  HC.cbSize := SizeOf(HC);
  HC.dwFlags := 0;
  HC.lpszDefaultScheme := 0;
  Result := SystemParametersInfoW($42, SizeOf(HC), HC, 0) and ((HC.dwFlags and 1) <> 0);
#ifdef Preview
  if ExpandConstant('{param:ForceHC|0}') = '1' then Result := True;
#endif
end;

// A dark title bar the supported way (DWM): dark mode on Windows 10 2004+ / 11, and on Windows 11 the caption and
// text colours too. Anything older, or a failing call, keeps the light bar. Never in high contrast (not called).
procedure DarkTitleBar(Wnd: HWND);
var V: Cardinal;
begin
  try
    V := 1;
    if DwmSetWindowAttribute(Wnd, 20, V, 4) <> 0 then
      DwmSetWindowAttribute(Wnd, 19, V, 4);        // the pre-2004 number of the same switch
    V := cBg;  DwmSetWindowAttribute(Wnd, 35, V, 4);   // DWMWA_CAPTION_COLOR (Windows 11)
    V := cFg;  DwmSetWindowAttribute(Wnd, 36, V, 4);   // DWMWA_TEXT_COLOR (Windows 11)
  except
  end;
end;

procedure InitializeWizard;
var
  I, Right: Integer;
  Names: array[0..2] of String;
begin
  AddHelperPage;
#ifdef WithHelper
  // one optional component: the "Full installation" drop-down has nothing to choose, so the list takes its place
  WizardForm.ComponentsList.Height := WizardForm.ComponentsList.Height + (WizardForm.ComponentsList.Top - WizardForm.TypesCombo.Top);
  WizardForm.ComponentsList.Top := WizardForm.TypesCombo.Top;
  WizardForm.TypesCombo.Visible := False;
#endif
  Dark := not IsHighContrast;
  if not Dark then Exit;
  DarkTitleBar(WizardForm.Handle);
  WizardForm.WelcomeLabel1.StyleElements := [];
  WizardForm.FinishedHeadingLabel.StyleElements := [];
  WizardForm.PageNameLabel.StyleElements := [];
  WizardForm.PageDescriptionLabel.StyleElements := [];
  WizardForm.WelcomeLabel1.Font.Color := cAmber;
  WizardForm.FinishedHeadingLabel.Font.Color := cAmber;
  WizardForm.PageNameLabel.Font.Color := cAmber;
  WizardForm.PageDescriptionLabel.Font.Color := cDim;
  WizardForm.WelcomeLabel1.Color := cBg;       // an un-themed label would paint white
  WizardForm.FinishedHeadingLabel.Color := cBg;
  WizardForm.PageNameLabel.Color := cBg;
  WizardForm.PageDescriptionLabel.Color := cBg;
  // step chips like the Scrape Helper's tabs: the header's right side, on the title line, left of the picture
  Names[0] := '1  Folder'; Names[1] := '2  Options'; Names[2] := '3  Install';
  Right := WizardForm.WizardSmallBitmapImage.Left - ScaleX(14);
  for I := 2 downto 0 do
  begin
    Chips[I] := TNewStaticText.Create(WizardForm);
    Chips[I].Parent := WizardForm.MainPanel;
    Chips[I].StyleElements := [];
    Chips[I].AutoSize := True;
    Chips[I].Caption := ' ' + Names[I] + ' ';
    Chips[I].Color := cPanel;
    Chips[I].Font.Color := cDim;
    Right := Right - Chips[I].Width;
    Chips[I].Left := Right;
    Chips[I].Top := ScaleY(8);
    Right := Right - ScaleX(6);
  end;
end;

procedure CurPageChanged(CurPageID: Integer);
var I, Cur: Integer;
begin
  if not Dark then Exit;
  case CurPageID of
    wpSelectDir: Cur := 0;
    wpSelectComponents, wpSelectTasks: Cur := 1;
    wpReady, wpPreparing, wpInstalling: Cur := 2;
  else Cur := -1;
  end;
  for I := 0 to 2 do
  begin
    Chips[I].Visible := Cur >= 0;
    if I = Cur then begin Chips[I].Color := cAmber; Chips[I].Font.Color := cBg; end
    else begin Chips[I].Color := cPanel; Chips[I].Font.Color := cDim; end;
  end;
end;

// ---- what the uninstaller may remove ------------------------------------------------------------------------------
// Only what is named here, and only files: CartShelf's own settings and logs, and the caches it makes again. Anything else in
// the folder stays (roms, saves, labels, covers, boxart, cartphotos, videos, shapes, consoles, carts, wallpapers,
// backups, whatever the user put there), and a folder goes only when it is empty. No link (junction, symbolic link)
// is followed or removed. A name not in the list: left over, no harm.
const
  OwnFiles = 'config.json|theme.json|state.json|desk.json|desk_more.json|folders.json|custom_shelves.json|known_games.json|' +
             'emulators.json|found_emulators.json|pads.json|background.json|accounts.json|rom_folders.json|not_sure.json|controls.json|' +
             'cartshelf.log|crash.log|fault.log|fault-last.log|perf.log|selftest.log|selftest.txt|diagnostics.txt|cartshelf.lock|' +
             'retroshelf.log|retroshelf.lock';  // OLD-NAME: the log and lock from before the rename (in either folder)
  // folder: what CartShelf writes into it
  OwnCaches = 'cache:library.json,labels-size.json|cache\labels:*.rsc,*.part|cache\consoles:*.rsc,*.part|cache\standins:*.rsc,*.part|' +
              'cache\launcher_icons:*.png,*.from|cache\epic_covers:*.jpg,*.part,missing.json|cache\custom_labels:*.png,*.from|' +
              'achievements\gamelists:*.json|achievements:progress.json,hashes.json';
  HelperFiles = 'settings.json';
  HelperCaches = 'cache\api:*.json|cache\covers:*.png,*.jpg,*.jpeg,*.webp|cache\animated:*.png,*.webp,*.webm,*.mp4,*.gif';
  cLink = $400;       // FILE_ATTRIBUTE_REPARSE_POINT
  cFolder = $10;      // FILE_ATTRIBUTE_DIRECTORY

function Base(Local: Boolean): String;
begin
#ifdef TestAppData
  if Local then Result := '{#TestAppData}\Local' else Result := '{#TestAppData}\Roaming';
#else
  if Local then Result := ExpandConstant('{localappdata}') else Result := ExpandConstant('{userappdata}');
#endif
end;

// A folder that is there, and no link.
function RealFolder(Dir: String): Boolean;
var FR: TFindRec;
begin
  Result := False;
  if FindFirst(Dir, FR) then
  begin
    Result := ((FR.Attributes and cFolder) <> 0) and ((FR.Attributes and cLink) = 0);
    FindClose(FR);
  end;
end;

// The part of S before the first Sep; S becomes the rest.
function Cut(var S: String; Sep: String): String;
var P: Integer;
begin
  P := Pos(Sep, S);
  if P = 0 then begin Result := S; S := ''; end
  else begin Result := Copy(S, 1, P - 1); S := Copy(S, P + 1, Length(S)); end;
end;

// The files in Dir that Mask ("name" or "*.ext") means: no folders, no links.
procedure RemoveFiles(Dir, Mask: String);
var FR: TFindRec;
begin
  if FindFirst(Dir + '\' + Mask, FR) then
  begin
    try
      repeat
        if ((FR.Attributes and cFolder) = 0) and ((FR.Attributes and cLink) = 0) and
           // (Windows also finds "x.json5" for "*.json" by its short name)
           ((Pos('*', Mask) = 0) or (CompareText(ExtractFileExt(FR.Name), ExtractFileExt(Mask)) = 0)) then
          DeleteFile(Dir + '\' + FR.Name);
      until not FindNext(FR);
    finally
      FindClose(FR);
    end;
  end;
end;

// Every folder on the way from Root to Root\Part is real.
function RealPath(Root, Part: String): Boolean;
begin
  Result := RealFolder(Root);
  while Result and (Part <> '') do
  begin
    Root := Root + '\' + Cut(Part, '\');
    Result := RealFolder(Root);
  end;
end;

procedure RemoveOwn(Root, Files, Caches: String);
var Part, Masks: String;
begin
  if not RealFolder(Root) then Exit;
  while Files <> '' do RemoveFiles(Root, Cut(Files, '|'));
  while Caches <> '' do
  begin
    Masks := Cut(Caches, '|');
    Part := Cut(Masks, ':');
    if RealPath(Root, Part) then
    begin
      while Masks <> '' do RemoveFiles(Root + '\' + Part, Cut(Masks, ','));
      RemoveDir(Root + '\' + Part);                  // (only an empty one goes)
    end;
  end;
  if RealPath(Root, 'cache') then RemoveDir(Root + '\cache');
  RemoveDir(Root);
end;

// Yes to one of the two questions. A silent uninstall is never asked: No. Enter = No.
function Asked(Words, Dir: String): Boolean;
begin
#ifdef TestAppData
  if ExpandConstant('{param:Answer|}') <> '' then
  begin
    Result := CompareText(ExpandConstant('{param:Answer|}'), 'yes') = 0;
    Exit;
  end;
#endif
  Result := not UninstallSilent and (MsgBox(Words + #13#10#13#10 + Dir, mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Dir, OldDir, Shown: String;
  I: Integer;
begin
#ifndef TestAppData
  if CurUninstallStep = usUninstall then
  begin
    // "Start CartShelf when Windows starts": gone with the program (only CartShelf's own value, and its name before the rename)
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'CartShelf');
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'RetroShelf');  // OLD-NAME
  end;
#endif
  if CurUninstallStep = usPostUninstall then
  begin
    // today's folder and the one from before the rename (copied once, left as it was): one question for both
    Dir := Base(False) + '\CartShelf';
    OldDir := Base(False) + '\RetroShelf';  // OLD-NAME
    Shown := '';
    if RealFolder(Dir) then Shown := Dir;
    if RealFolder(OldDir) then
    begin
      if Shown <> '' then Shown := Shown + #13#10;
      Shown := Shown + OldDir;
    end;
    if (Shown <> '') and
       Asked('Remove CartShelf''s settings, sign-ins, favourites, play times and shelves?' + #13#10#13#10 +
             'Your games, saves, pictures and backups stay, and any other file in that folder. ' +
             'Another CartShelf on this PC uses the same settings.', Shown) then
      for I := 0 to 1 do
      begin
        if I = 1 then Dir := OldDir;
        if RealFolder(Dir) then
          RemoveOwn(Dir, OwnFiles, OwnCaches);
      end;
    // the Scrape Helper keeps the user's own SteamGridDB key there
    Dir := Base(False) + '\CartShelfHelper';
    OldDir := Base(False) + '\RetroShelfHelper';  // OLD-NAME
    Shown := '';
    if RealFolder(Dir) then Shown := Dir;
    if RealFolder(OldDir) then
    begin
      if Shown <> '' then Shown := Shown + #13#10;
      Shown := Shown + OldDir;
    end;
    if (Shown <> '') and
       Asked('Remove the Scrape Helper''s settings, including your SteamGridDB key?' + #13#10#13#10 +
             'The pictures and videos it made stay, and any other file in that folder.', Shown) then
      for I := 0 to 1 do
      begin
        if I = 1 then Dir := OldDir;
        if RealFolder(Dir) then
          RemoveOwn(Dir, HelperFiles, '');
      end;
#ifdef WithHelper
    // its downloaded covers / API answers, made again on its next run: no question, never anything else
    RemoveOwn(Base(True) + '\CartShelfHelper', '', HelperCaches);
    RemoveOwn(Base(True) + '\RetroShelfHelper', '', HelperCaches);  // OLD-NAME
#endif
  end;
end;
