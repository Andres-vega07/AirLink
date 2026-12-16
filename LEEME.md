# AirLink para Windows · 4.3.0

[Portada del proyecto](README.md) · [Créditos y participación de IA](CREDITOS.md) · [Licencias](LICENSE.md) · [Política de seguridad](SECURITY.md#informar-de-una-vulnerabilidad)

<p align="center">
  <img src="docs/idle.png" width="43%" alt="Receptor disponible con la onda de espera">
  &nbsp;&nbsp;
  <img src="docs/details.png" width="43%" alt="Detalles de audio antes de conectar el iPhone">
</p>

AirLink es un receptor de audio inalámbrico para Windows compatible con AirPlay. AirPlay y FairPlay son marcas de Apple Inc. Este proyecto es independiente de Apple.

## Licencias y seguridad

AirLink aún no tiene una licencia general. Consulta los [avisos por componente](LICENSE.md) y los [permisos pendientes](CREDITOS.md#pendientes-antes-de-publicar) antes de redistribuir el código o el ejecutable.

Usa el receptor en una red privada de confianza. Para comunicar una vulnerabilidad, sigue la [guía de reporte privado](SECURITY.md#informar-de-una-vulnerabilidad). Evita publicar registros o datos de emparejamiento.

## Idioma de la interfaz

Al arrancar, la aplicación usa el idioma de visualización de Windows. Las variantes de español cargan [es.json](translations/es.json). El inglés y los idiomas sin traducción usan [en.json](translations/en.json). Para volver a detectar el idioma, elige **Salir de AirLink** en la bandeja y abre la aplicación de nuevo.

Para personalizar un mensaje, cambia solo su valor en el JSON. Conserva el nombre de la clave y los marcadores como `{name}`. Por ejemplo, puedes cambiar el valor de `playing` de «Reproduciendo» a «Sonando». Reinicia el programa desde el código para probarlo o vuelve a compilar para incorporarlo al ejecutable.

[language.py](language.py) busca el archivo por código de idioma. Para añadir portugués, por ejemplo, copia el JSON inglés a `translations/pt.json`, cambia `code` a `pt`, indica el nombre en `language` y traduce los valores de `translations`. El inglés sirve de respaldo cuando falta una traducción.

## Entorno probado

Probamos la aplicación en un PC con Windows 11 x64 (compilación 26300) y un iPhone en la misma red local. Con Apple Music observamos ALAC estéreo a 44,1 kHz y 16 bits. Un emisor local de prueba permitió comprobar ALAC a 48 kHz y 24 bits. Queda pendiente confirmar ese formato desde un iPhone.

El equipo tenía Python 3.14 por defecto. Para reproducir la configuración que funcionó usamos CPython 3.13.17 de 64 bits en un entorno virtual. La compatibilidad con 3.14 queda pendiente de verificación. El entorno virtual utiliza la versión del intérprete que lo crea. Consulta los [pasos para preparar otro equipo](README.md#run-from-source).

## Uso y portabilidad

Para usar el reproductor en otro PC propio con Windows 11 x64 basta con copiar **AirLink.exe**. Puedes moverlo, cambiarle el nombre o abrirlo desde una USB si Windows permite ejecutar programas allí. Incluye Python, Qt, el receptor y los códecs. El iniciador usa .NET Framework de Windows. Necesita espacio de escritura local y acceso a la red. No se ha probado en otro PC físico.

Antes de publicar el código o el ejecutable, revisa los [créditos y permisos pendientes](CREDITOS.md).

El primer inicio extrae el entorno a `%LOCALAPPDATA%\OpenAirPlay\runtime`. Los siguientes reutilizan esa carpeta. El archivo es autónomo, aunque guarda en el perfil local sus ajustes, emparejamientos y registros. No copies la carpeta de emparejamientos entre equipos. En un PC diferente el nombre inicial será el de ese PC.

En el equipo de desarrollo el acceso directo de Inicio apunta a `%LOCALAPPDATA%\Programs\OpenAirPlay\AirLink.exe`. La copia del escritorio se puede trasladar. Para desactivar el arranque usa Administrador de tareas → Aplicaciones de inicio → AirLink. El inicio automático es por usuario y no viaja con la copia portátil.

1. Pulsa los audífonos con la señal Wi-Fi en la bandeja. Durante la reproducción, el punto central se vuelve verde. La X oculta el panel y la música continúa. Con el botón derecho puedes salir de la aplicación.
2. Con el PC y el iPhone en la misma red local de confianza selecciona el nombre del PC como destino AirPlay. El receptor utiliza mDNS y el puerto 7000.
3. Abre los tres puntos para consultar la entrada, el PCM entregado a Windows y el parlante. El lápiz cambia el nombre. Pasa el cursor por cada fila para ver las ayudas.

## Cómo funciona

| Archivo y líneas | Cambio |
| --- | --- |
| portable-launcher.cs 22–26 y app_lifecycle.py 18–60 | Un evento de Windows permite que una segunda apertura muestre el panel existente sin iniciar otro receptor. |
| app_lifecycle.py 63–117 y receiver_ui.py 162–175 | Mientras la ventana nunca se haya mostrado, conserva solo el estado de la canción. Carga Qt Quick y la carátula al abrir el panel por primera vez. |
| ap2/connections/audio.py 424 y 456 | PyAudio y PyAV se importan en el proceso que reproduce. Los otros procesos evitan cargar esas bibliotecas. |
| receiver_ui.py 198–238, 405 y 452 | Tolera una pérdida breve de red, reinicia al cambiar la ruta o al despertar y espacia los reintentos hasta 30 segundos. Consulta el parlante durante la sesión. |
| build_portable.py 21–51 y 73–91 | Selecciona los componentes de Qt y Python usados por el reproductor. Omite herramientas de desarrollo y módulos ajenos al reproductor. |
| app_lifecycle.py 121–175 | Tras el arranque se comprueban las carpetas generadas de la caché. Se conservan la actual, la anterior y los procesos aún activos. No se tocan las copias del escritorio ni los emparejamientos. |
| crear-iconos.ps1, build_portable.py 135 y receiver_ui.py 488–512 | El icono de audífonos usa diez tamaños en el ejecutable. La bandeja adapta el símbolo al tema de Windows y colorea el punto de la señal cuando el receptor reproduce audio. |
| ui/Main.qml 29–31, 81–85 y 148–167 | Fondo más oscuro abajo y transiciones de color, carátula, título y artista. |
| player_ui.py 31 y 165 | Muestreo del tono dominante y validación de la imagen recibida. |
| ui/Main.qml 280, 301 y 360 | Siete barras de audio real, detalles y desvanecido de ayudas de 100 ms. |

## Cambiar la onda de espera

En `ui/Wave.js` la función `heightAt(x, seconds)` calcula la altura de la línea blanca. El parámetro x recorre la ventana de 0 a 1. La posición horizontal depende de `x - t / 8.5`. Un número mayor que 8.5 ralentiza el recorrido. El término `bend` cambia el ancho de las crestas. La variable `amplitude` modifica su altura. Las ondas secundarias se mueven con ritmos diferentes y generan variaciones durante el recorrido.

En `ui/Main.qml` 169–216, Canvas dibuja una curva suave con 96 segmentos y un temporizador de 33 ms. Se pausa al ocultar la ventana, abrir los detalles o salir del estado disponible. Se trata de una animación decorativa. Las siete barras de la canción sí se alimentan del PCM a través de memoria compartida.

## Desarrollo y pruebas

Abre esta carpeta en VS Code y guarda los cambios.

- **F5** ejecuta el código del proyecto. Primero cierra el receptor con **Salir de AirLink**. Si ya está activo, la segunda apertura recupera la ventana existente.
- **Ctrl+Mayús+B** crea el ejecutable mediante [la tarea de compilación](.vscode/tasks.json). Equivale a ejecutar `.\build-exe.cmd` en la terminal de PowerShell. No hace falta cerrar el receptor para compilar.

El nombre del archivo se define en `exe_name` en [build_portable.py](build_portable.py). Puedes cambiarlo independientemente de la versión. La compilación deja el resultado en la ruta que muestra la terminal y conserva las copias del escritorio y de Inicio.

El entorno de desarrollo local está en `%LOCALAPPDATA%\OpenAirPlay\dev41\.venv`. El nombre dev41 corresponde al entorno compartido por las dos versiones. Ejecuta estas órdenes de PowerShell desde la carpeta del proyecto.

~~~powershell
$py = "$env:LOCALAPPDATA\OpenAirPlay\dev41\.venv\Scripts\python.exe"
& $py -B -m unittest test_language test_lifecycle test_player_ui test_recovery test_now_playing test_spectrum test_clock_v32 test_playback_v3
& $py -B test_depth_v33.py
.\build-exe.cmd
~~~

El nuevo ejecutable queda en `%LOCALAPPDATA%\OpenAirPlay\build\AirLink.exe`. Si cambias el entorno, revisa el intérprete de .vscode, las dependencias de requirements-windows-tested.txt y la variable OPENAIRPLAY_PYTHON.

El archivo [logo-fuente.png](logo-fuente.png) es un PNG cuadrado con fondo transparente. Para regenerar la versión clara, la oscura y el archivo ICO, ejecuta `.\crear-iconos.ps1` en PowerShell 7 antes de compilar. Si cambias de diseño, revisa también la posición del punto en `refresh_tray` de [receiver_ui.py](receiver_ui.py) y la prueba `test_headphone_icon` de [test_player_ui.py](test_player_ui.py). La animación de espera se dibuja por separado.

Para diagnosticar problemas consulta `%LOCALAPPDATA%\OpenAirPlay\session.log`. SESSION SDP indica el formato que ofrece el emisor. INPUT y OUTPUT indican la entrada y el PCM entregado al sistema. TRACK registra qué metadatos llegaron. Las pruebas locales cubren ALAC 44,1 kHz y 16 bits y ALAC 48 kHz y 24 bits. La selección del formato depende del emisor. No se fuerza el remuestreo a 48 kHz.

El [README original](docs/README-upstream.md) describe la base del receptor. Las pruebas de integración test_alac_local.py y test_modes_local.py utilizan puertos temporales de red y la primera emite una señal de volumen bajo.
