#!/bin/bash
set -eu
/usr/bin/osascript -e 'display dialog "SSH разрешает удалённый вход в учётную запись Mac. В разделе «Общий доступ» включите «Удалённый вход», выберите «Только эти пользователи» и укажите нужную учётную запись. Полный доступ к диску не требуется." buttons {"Отмена", "Открыть настройки"} default button 2 cancel button 1'
/usr/bin/open 'x-apple.systempreferences:com.apple.Sharing-Settings.extension'
