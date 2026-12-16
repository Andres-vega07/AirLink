# AirLink security policy

## Reporting a vulnerability

Please report security issues privately in English or Spanish. Keep technical details out of public issues, pull requests and discussions.

1. Open [Security → Advisories](https://github.com/Andres-vega07/AirLink/security/advisories). If **Report a vulnerability** is available, use it to send a private report.
2. If that option is missing, use an existing private channel with [@Andres-vega07](https://github.com/Andres-vega07). If you have no direct contact, open an [issue](https://github.com/Andres-vega07/AirLink/issues/new) requesting a private channel. A suitable message is “@Andres-vega07, could you arrange a private channel for a security report?” Share only that request. Wait for a private channel before sending any details.

Include the AirLink version or commit, Windows version, whether you used the portable build or source, the affected feature, observed impact and minimal steps to reproduce on equipment you control. Redact device names, addresses and personal data. Never attach pairing files, keys, PINs, full session logs or raw network captures.

## Versions and scope

The current development branch is `main`. The documented Windows build is 4.3.0. Please identify your exact revision. There is no published maintenance schedule for older builds or guaranteed response time.

Relevant areas include network discovery, pairing, audio and artwork handling, the desktop interface and the portable launcher. Please coordinate disclosure privately so the issue can be assessed and users can be informed of fixes or mitigations.

## Running the receiver

Use a trusted private network. Keep Windows Firewall enabled and avoid exposing receiver ports to the internet. Closing the panel leaves the receiver active. Choose **Quit AirLink** in the system tray to stop it. Keep the local settings, logs and pairing data under `%LOCALAPPDATA%\OpenAirPlay` private.

## Informar de una vulnerabilidad

Puedes escribir en español. En [Seguridad → Avisos](https://github.com/Andres-vega07/AirLink/security/advisories), usa **Report a vulnerability** si aparece. Si no está disponible, contacta por privado con [@Andres-vega07](https://github.com/Andres-vega07) o [abre un issue](https://github.com/Andres-vega07/AirLink/issues/new) con el único mensaje «@Andres-vega07, ¿podrías habilitar un canal privado para un reporte de seguridad?». Espera a tener ese canal para compartir los detalles.

En privado, indica la versión de AirLink y Windows, cómo iniciaste el receptor, el impacto y los pasos mínimos para reproducir el problema en tus propios equipos. Omite claves, PIN, emparejamientos, registros completos y datos personales. Para detener la recepción, elige **Salir de AirLink** en la bandeja.
