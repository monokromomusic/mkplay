# MKPLAY para la TrimUI Brick

Un reproductor para DJ en la palma de tu mano. Versión en Python + pygame + numpy para Knulli,
con el mismo diseño y controles que la web (0.5.0 alpha).

- `mkplay/` va en `/userdata/roms/ports/mkplay/`
- `MKPLAY.sh` va suelto en `/userdata/roms/ports/`
- La música va en `/userdata/music/`: carpeta `music` de la microSD, o `share` → `music` por Wi-Fi

La carpeta `mkplay/libs/` (numpy para Python 3.12 ARM64) no está en el repo porque pesa
mucho; cómo armarla, y cómo pasar música sin código, está en [`mkplay/README.md`](mkplay/README.md).
