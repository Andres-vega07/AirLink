# Créditos de la adaptación para Windows

El receptor de audio se basa en [openairplay/airplay2-receiver](https://github.com/openairplay/airplay2-receiver/tree/6c343d3679ddb561c61566985acaaf587d0a3bd3). Agradecemos a sus autores y colaboradores la implementación en Python del receptor. Se conserva el [README original](docs/README-upstream.md).

La adaptación para Windows incorpora la interfaz de bandeja, la carátula y la animación de espera, ajustes de reproducción y sincronización, recuperación de la conexión y empaquetado en un ejecutable.

## Referencias y participación

- Los módulos heredados de [HAP](ap2/pairing/hap.py) y [SRP](ap2/pairing/srp.py) contienen fragmentos que coinciden con [HAP-python](https://github.com/ikalchev/HAP-python) y [pyhomekit](https://github.com/henridwyer/pyhomekit), respectivamente. Consulta la [comparación y las atribuciones](LICENSE.md#component-notices) y los [textos de las licencias](LICENSES/).
- La aplicación utiliza [PyAV](https://github.com/PyAV-Org/PyAV) para decodificar audio, [python-zeroconf](https://github.com/python-zeroconf/python-zeroconf) para el descubrimiento local y [pycaw](https://github.com/AndreMiras/pycaw) para consultar dispositivos de sonido. Las versiones están en [requirements-windows-tested.txt](requirements-windows-tested.txt).
- Durante el desarrollo se usó [pyatv](https://github.com/postlund/pyatv) como cliente de prueba para comprobar la conexión.
- [Andres-vega07](https://github.com/Andres-vega07) definió el diseño y el comportamiento del reproductor y probó las versiones en Windows con un iPhone. OpenAI Codex participó en la implementación y depuración de la interfaz, la sincronización, la recuperación de conexiones y el empaquetado, además de las pruebas y la documentación.

## Avisos que se conservan en el código

| Archivo | Atribución y licencia indicadas en el archivo |
| --- | --- |
| [ap2/dxxp.py](ap2/dxxp.py) | systemcrash, 2021. GPLv2. |
| [ap2/fairplay3.py](ap2/fairplay3.py) | systemcrash, 2022. GPLv2. El encabezado también reconoce la implementación original de OmgHax en C y a Foxsen. |
| [ap2/airplay1.py](ap2/airplay1.py) | skaman, SIFTeam, 2012. GNU Library General Public License, versión 2 o posterior. |

AirPlay y FairPlay son marcas de Apple Inc. Esta adaptación es independiente y no está patrocinada ni aprobada por Apple.

El icono de audífonos con señal Wi-Fi se generó para esta adaptación con la herramienta de generación de imágenes de OpenAI. Las imágenes de referencia sirvieron para describir el concepto. El script `crear-iconos.ps1` produce las variantes de Windows a partir de `logo-fuente.png`.

## Pendientes antes de publicar

- Confirmar con los titulares las condiciones para redistribuir el código modificado y el ejecutable. En la revisión de origen no se encontró una licencia general. [GitHub explica los permisos de un repositorio público](https://docs.github.com/es/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository).
- Confirmar si los avisos GPLv2 permiten versiones posteriores y resolver la posible incompatibilidad con Apache 2.0 en el receptor. Conservar los avisos, documentar cambios y fechas, incluir las licencias aplicables y facilitar el código fuente correspondiente según las condiciones de distribución de la [GPLv2](https://opensource.org/license/gpl-2.0) y demás licencias.
- Revisar las [dependencias de Windows](requirements-windows-tested.txt), en especial los enlaces a x264 y x265 y los binarios de [Qt](https://www.qt.io/development/open-source-lgpl-obligations) y [FFmpeg](https://www.ffmpeg.org/legal.html). Preparar los avisos, licencias y fuentes que correspondan a las versiones incluidas.
- Comprobar el nombre y el diseño elegidos para publicación. Revisar las [directrices de Apple](https://www.apple.com/legal/intellectual-property/guidelinesfor3rdparties.html) sobre marcas y referencias a compatibilidad.
- Revisar FairPlay, las claves incorporadas y el historial completo antes de divulgarlo. Excluir emparejamientos, configuraciones privadas, registros, claves locales y el entorno virtual.
