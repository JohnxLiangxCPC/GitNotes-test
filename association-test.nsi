; Disposable per-user hook test, includes only an argument recorder.
Unicode true
RequestExecutionLevel user
SilentInstall silent
SilentUnInstall silent
Name "Association lifecycle probe"
OutFile "setup-${BUILD}.exe"
!include LogicLib.nsh
!define MAINBINARYNAME "gitnotes"
!macro UPDATEFILEASSOC
  System::Call "shell32::SHChangeNotify(i,i,i,i) (0x08000000, 0x1000, 0, 0)"
!macroend
!include "associations.nsh"

Section
  SetRegView 64
  SetOutPath "$INSTDIR"
  File /oname=gitnotes.exe "receipt-${BUILD}.exe"
  WriteUninstaller "$INSTDIR\remove.exe"
  !insertmacro NSIS_HOOK_POSTINSTALL
SectionEnd

Section "Uninstall"
  SetRegView 64
  Delete "$INSTDIR\gitnotes.exe"
  !insertmacro NSIS_HOOK_POSTUNINSTALL
SectionEnd
