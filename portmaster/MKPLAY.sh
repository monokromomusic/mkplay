#!/bin/bash
# MKPLAY — un reproductor para DJ en la palma de tu mano.
# Lanzador para PortMaster (R36S y otras consolas con ArkOS, dArkOS, ROCKNIX, muOS, Knulli...).

XDG_DATA_HOME=${XDG_DATA_HOME:-$HOME/.local/share}

if [ -d "/opt/system/Tools/PortMaster/" ]; then
  controlfolder="/opt/system/Tools/PortMaster"
elif [ -d "/opt/tools/PortMaster/" ]; then
  controlfolder="/opt/tools/PortMaster"
elif [ -d "$XDG_DATA_HOME/PortMaster/" ]; then
  controlfolder="$XDG_DATA_HOME/PortMaster"
else
  controlfolder="/roms/ports/PortMaster"
fi

source $controlfolder/control.txt
[ -f "${controlfolder}/mod_${CFW_NAME}.txt" ] && source "${controlfolder}/mod_${CFW_NAME}.txt"
get_controls

GAMEDIR="/$directory/ports/mkplay"
cd "${GAMEDIR}"

> "${GAMEDIR}/log.txt" && exec > >(tee "${GAMEDIR}/log.txt") 2>&1

# Música: en Knulli usa /userdata/music; en las demás, la carpeta music del port
if [ -d "/userdata/music" ]; then
  MUSIC="/userdata/music"
else
  MUSIC="${GAMEDIR}/music"
fi
mkdir -p "${MUSIC}"

# Python 3.11 de PortMaster (se descarga solo la primera vez si hace falta)
runtime="python_3.11"
export python_dir="$HOME/python_3.11"
mkdir -p "${python_dir}"

if [ ! -f "$controlfolder/libs/${runtime}.squashfs" ]; then
  if [ ! -f "$controlfolder/harbourmaster" ]; then
    pm_message "MKPLAY necesita la versión más reciente de PortMaster: https://portmaster.games/"
    sleep 5
    exit 1
  fi
  $ESUDO $controlfolder/harbourmaster --quiet --no-check runtime_check "${runtime}.squashfs"
fi

if [[ "$PM_CAN_MOUNT" != "N" ]]; then
  $ESUDO umount "${python_dir}"
fi
$ESUDO mount "$controlfolder/libs/${runtime}.squashfs" "${python_dir}"

# Botones: MKPLAY lee el mapeo de PortMaster y solo pide confirmar la A la primera vez
export SDL_GAMECONTROLLERCONFIG="$sdl_controllerconfig"
export PYGAME_HIDE_SUPPORT_PROMPT=1

$GPTOKEYB "python3" &
pm_platform_helper "${python_dir}/bin/python3"

source "${python_dir}/bin/activate"
export PYTHONHOME="${python_dir}"
export PYTHONPATH="${GAMEDIR}/pylib"
export PYTHONPYCACHEPREFIX="${GAMEDIR}/${runtime}.cache"

"${python_dir}/bin/python3" "${GAMEDIR}/mkplay.py" --fullscreen --music "${MUSIC}"

if [[ "$PM_CAN_MOUNT" != "N" ]]; then
  $ESUDO umount "${python_dir}"
fi

pm_finish
