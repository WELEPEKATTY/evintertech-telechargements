# Session graphique EvinTechGO ouverte d'office sur le premier écran.
if [ -z "$DISPLAY" ] && [ "$(tty)" = /dev/tty1 ]; then
  exec startx -- -nolisten tcp >/tmp/session-evintechgo.log 2>&1
fi
