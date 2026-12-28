; Advertise Git Notes without replacing another editor or touching UserChoice.
!define NOTES_CLASS "GitNotes.Markdown"
!define NOTES_KEY "Software\Classes\${NOTES_CLASS}"

!macro NSIS_HOOK_POSTINSTALL
  WriteRegStr HKCU "${NOTES_KEY}" "" "Git Notes Markdown"
  WriteRegStr HKCU "${NOTES_KEY}\DefaultIcon" "" '"$INSTDIR\${MAINBINARYNAME}.exe",0'
  WriteRegStr HKCU "${NOTES_KEY}\shell\open\command" "" '"$INSTDIR\${MAINBINARYNAME}.exe" "%1"'
  WriteRegStr HKCU "Software\Classes\.md\OpenWithProgids" "${NOTES_CLASS}" ""
  WriteRegStr HKCU "Software\Classes\.markdown\OpenWithProgids" "${NOTES_CLASS}" ""
  !insertmacro UPDATEFILEASSOC
!macroend

!macro NSIS_HOOK_POSTUNINSTALL
  ; A newer installation may now own the registration at another path.
  ReadRegStr $R0 HKCU "${NOTES_KEY}\shell\open\command" ""
  ${If} $R0 == '"$INSTDIR\${MAINBINARYNAME}.exe" "%1"'
    DeleteRegValue HKCU "Software\Classes\.md\OpenWithProgids" "${NOTES_CLASS}"
    DeleteRegValue HKCU "Software\Classes\.markdown\OpenWithProgids" "${NOTES_CLASS}"
    DeleteRegKey HKCU "${NOTES_KEY}"
    !insertmacro UPDATEFILEASSOC
  ${EndIf}
!macroend
