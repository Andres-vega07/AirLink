<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="ui/logo-white.png">
    <img src="ui/logo-black.png" alt="Headphones enclosing a wireless signal" width="84">
  </picture>
</p>

<h1 align="center">AirLink</h1>

<p align="center">
  A wireless audio receiver for Windows, compatible with AirPlay.<br>
  <strong>Windows 11 x64 · v4.3.0 · English and Spanish</strong>
</p>

<p align="center">
  <a href="#start-listening">Quick start</a> ·
  <a href="#run-from-source">Development</a> ·
  <a href="#what-we-tested">Test results</a> ·
  <a href="#origins-and-credits">Credits</a> ·
  <a href="LICENSE.md">License</a> ·
  <a href="SECURITY.md">Security policy</a> ·
  <a href="LEEME.md">Guía en español</a>
</p>

<p align="center">
  <img src="docs/idle-en.png" width="43%" alt="The idle receiver with a white wave and the status Available on AirPlay">
  &nbsp;&nbsp;
  <img src="docs/details-en.png" width="43%" alt="Audio details before a device connects, with the input, output and speaker fields empty">
</p>

<p align="center"><em>Waiting for a connection and viewing audio details. Both screenshots use the sample receiver name Studio PC.</em></p>

AirLink is an independent Windows adaptation of [openairplay/airplay2-receiver](https://github.com/openairplay/airplay2-receiver). It starts listening in the system tray as soon as you launch it. Choose the music and control playback on your phone.

During playback, the panel shows the song title, artist and cover when the sender provides them. The background takes its colors from the artwork. Seven bars respond to the decoded audio. The white wave shown above is the idle animation.

## Start listening

1. Connect your PC and iPhone to the same trusted local network. Select the speakers or headphones you want to use in Windows.
2. Run `AirLink.exe` if you already have a build, or [run from source](#run-from-source). The portable executable includes Python, Qt and the audio libraries.
3. Open the audio output picker in the iPhone Control Center. Select your computer's name and start a song.
4. Click the headphones in the Windows tray to open the panel. The center dot turns green during playback. Open **…** for audio details. Use the pencil to change the name the phone sees.

**Closing the panel** keeps the receiver running. To stop it, right-click the tray icon and choose **Quit AirLink**. A second launch opens the existing receiver.

**Optional startup at sign-in** works through a Windows shortcut. Put the executable in a stable location, press `Win + R`, enter `shell:startup` and place a shortcut there. Each Windows account needs its own shortcut.

## Interface language

At launch, the app reads the Windows display language. Spanish variants use [es.json](translations/es.json). English and unsupported languages use [en.json](translations/en.json). Changing the Windows display language takes effect the next time the receiver starts. Quit from the tray first, since closing the panel leaves the process running.

To change a label, edit its JSON value and keep the key and any `{name}` placeholder intact. Run from source again or rebuild the portable executable. The [language loader](language.py) accepts additional language files such as `pt.json` with a matching `code` of `pt`. Missing localized entries fall back to English.

## What we tested

The audio results below come from the Windows 4.2 tests. Version 4.3.0 keeps the same audio engine and adds automatic language selection. Both UI languages were tested with simulated Windows language settings.

| Test | Result |
| --- | --- |
| Development PC | Windows 11 x64, build 26300. CPython 3.13.17 x64 in a dedicated virtual environment. PySide6 Essentials 6.12.1, PyAV 19.0.2 and PyAudio 0.2.14. |
| iPhone and Apple Music on the same LAN | Real-time stereo ALAC at 44.1 kHz / 16-bit, with stereo PCM at 44.1 kHz / 16-bit sent to Windows. Title, artist and cover were received. |
| Local test sender on the PC | Generated stereo ALAC at 44.1 kHz / 16-bit and 48 kHz / 24-bit. Both reached Windows PCM at the matching rate and depth on the test system. |
| Offline sample check | [4,096 stereo frames](test_depth_v33.py) decoded and packed correctly at 24 bits. The 16-bit fallback also passed. |
| Recovery and interface | Tested tray behavior, metadata, the audio meter, clock correction and recovery from simulated network, resume and worker failures. |

**The iPhone test did not establish 48 kHz / 24-bit ALAC over AirPlay.** A track's quality label describes the source. In **Audio details**, *AirPlay input* shows the stream the sender negotiated. *Windows output* shows the PCM the app delivers to Windows. Windows or the output device can process it further.

The GUI focuses on real-time audio. It does not mirror the screen, force the sender's codec or provide playback controls. Testing covered one physical Windows PC. Other computers, audio drivers, senders and multi-room setups remain unverified.

## Run from source

The development PC defaults to Python 3.14. For this build we selected **Python 3.13.17 x64** explicitly to reproduce the working audio and packaging environment. Python 3.14 compatibility remains unverified. A [virtual environment](https://docs.python.org/3.13/library/venv.html) isolates packages and uses the Python version that created it.

Install 64-bit CPython 3.13 with the Windows Python launcher. Open PowerShell in the repository root and run the following commands. If the launcher cannot find 3.13, replace `py -3.13` with `& "C:\path\to\Python313\python.exe"`.

```powershell
py -3.13 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -V
& $py -m pip install -r requirements-windows-tested.txt
& $py -m pip check
.\iniciar.cmd
```

Use the [Windows dependency list](requirements-windows-tested.txt) for this GUI. The upstream `requirements.txt` is retained for reference. Exit any running tray instance before testing source changes. The included VS Code launch profile points to the development PC's environment. On another PC, use `.\iniciar.cmd` or update the `python` path in [launch.json](.vscode/launch.json) to `${workspaceFolder}/.venv/Scripts/python.exe`.

### Build the portable executable

Run `.\build-exe.cmd` or press **Ctrl + Shift + B** in VS Code. The build uses the virtual environment and the Windows .NET Framework 4.x C# compiler. The default output is `%LOCALAPPDATA%\OpenAirPlay\build\AirLink.exe`. The terminal prints the final path.

The first launch extracts the runtime into `%LOCALAPPDATA%\OpenAirPlay\runtime`. Later launches reuse it. Settings, pairing data and logs stay in the Windows user profile. Keep these files private when sharing diagnostics.

### Run the checks

From the repository root, using the same PowerShell session as above, run the following commands.

```powershell
& $py -B -m unittest test_language test_lifecycle test_player_ui test_recovery test_now_playing test_spectrum test_clock_v32 test_playback_v3
& $py -B test_depth_v33.py
```

The separate integration scripts [test_alac_local.py](test_alac_local.py) and [test_modes_local.py](test_modes_local.py) use temporary network ports. The ALAC test plays a low-level tone through the selected output.

## How it works

| Component | Responsibility |
| --- | --- |
| [Tray controller](receiver_ui.py) and [app lifecycle](app_lifecycle.py) | Keep a single instance, manage the receiver process, load the panel on demand and retry after interruptions. |
| [Receiver](ap2-receiver.py) and [protocol modules](ap2/) | Advertise the PC over mDNS, handle pairing and negotiate the audio stream. |
| [Audio worker](ap2/connections/audio.py) and [playback clock](ap2/connections/playback_clock.py) | Decode audio, buffer playback, correct timing gradually and send PCM to Windows. |
| [Metadata](now_playing.py), [meter](ap2/connections/spectrum.py) and [Qt interface](ui/Main.qml) | Update the artwork, colors and audio bars independently of the audio output. |
| [Builder](build_portable.py) and [launcher](portable-launcher.cs) | Package the app and its runtime into one Windows executable. |

## Troubleshooting

- **PC missing from the picker** — Check that the two devices can reach each other and that the network allows local mDNS discovery. Guest Wi-Fi can isolate devices.
- **Receiver cannot start** — Check for another receiver using TCP port 7000 with `Get-NetTCPConnection -LocalPort 7000`. Review `%LOCALAPPDATA%\OpenAirPlay\session.log` for errors.
- **Connected but silent** — Open **…** and check *Active speaker*. Check the Windows output device and volume mixer, then reconnect from the phone.

## Origins and credits

The Windows project builds on the work of the following contributors. The [original README](docs/README-upstream.md) documents the upstream receiver and its broader feature set.

| Source | Contribution |
| --- | --- |
| [OpenAirPlay contributors · 6c343d3](https://github.com/openairplay/airplay2-receiver/tree/6c343d3679ddb561c61566985acaaf587d0a3bd3) | Base Python receiver, service discovery, session handling, pairing and audio transport. |
| [HAP-python](https://github.com/ikalchev/HAP-python) and [pyhomekit](https://github.com/henridwyer/pyhomekit) | The inherited [HAP](ap2/pairing/hap.py) and [SRP](ap2/pairing/srp.py) modules contain portions matching these projects. See the [component notices](LICENSE.md#component-notices). |
| systemcrash, skaman and SIFTeam | Metadata parsing, FairPlay and legacy AirPlay components. [CREDITOS.md](CREDITOS.md) records the individual file notices and additional credits. |
| [PyAV](https://github.com/PyAV-Org/PyAV), [python-zeroconf](https://github.com/python-zeroconf/python-zeroconf) and [pycaw](https://github.com/AndreMiras/pycaw) | Runtime libraries for audio decoding, local discovery and Windows audio devices. |
| [pyatv](https://github.com/postlund/pyatv) | Client-side connection checks during development. The receiver runs independently of this test client. |

**Windows adaptation and AI assistance.** [Andres-vega07](https://github.com/Andres-vega07) directed the interface design, chose the playback behavior and tested successive builds on Windows with an iPhone. OpenAI Codex helped implement and debug the Windows interface, audio timing, recovery and packaging, and helped write tests and documentation. The headphones icon was generated with OpenAI's image generation tool.

## License

AirLink has no project-wide license. See [license terms by component](LICENSE.md) and [third-party notices](LICENSES/). The upstream revision does not state a single project-wide license. Several files carry their own notices. Review [credits and outstanding permissions](CREDITOS.md) before redistributing source or binaries. AirPlay and FairPlay are trademarks of Apple Inc. This independent project is not affiliated with or endorsed by Apple.

## Security policy

Read the [security policy](SECURITY.md) to report vulnerabilities privately. Use the receiver on trusted networks. Closing the panel keeps it running.

