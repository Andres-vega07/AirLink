# AirLink licensing

**AirLink has no project-wide license at this time.** The notices below identify rights granted by individual contributors and upstream projects. They do not grant permission to distribute the entire receiver or a Windows build. Each applicable license continues to govern the material it covers. This file does not restrict rights granted by those licenses or by law.

## Receiver and Windows adaptation

AirLink incorporates code and documentation from [openairplay/airplay2-receiver at 6c343d3](https://github.com/openairplay/airplay2-receiver/tree/6c343d3679ddb561c61566985acaaf587d0a3bd3). That revision contains individual notices but no general license was located. The original authors retain their rights. The Windows adaptation includes changes to playback, connection recovery and packaging, a desktop interface, translations and artwork. See [credits and provenance](CREDITOS.md).

## Component notices

| Material in AirLink | Attribution and scope | Included terms |
| --- | --- | --- |
| [DXXP parser](ap2/dxxp.py) | systemcrash, 2021 | [GPL v2](LICENSES/GPL-2.0.txt) |
| [FairPlay implementation](ap2/fairplay3.py) | systemcrash, 2022. The header credits OmgHax and Foxsen. Permissions for earlier implementations remain to be confirmed. | [GPL v2](LICENSES/GPL-2.0.txt) |
| [Legacy receiver](ap2/airplay1.py) | Copyright 2012 skaman (SIFTeam). Modified for this Windows adaptation. | [GNU Library GPL v2](LICENSES/LGPL-2.0.txt) or later |
| [HAP socket code](ap2/pairing/hap.py) | Portions match [HAP-python's server](https://github.com/ikalchev/HAP-python/blob/fbabe83c15f08c01654f5acac2e9e53a7aeeae05/pyhap/hap_server.py#L617-L665). Copyright [HAP-python Authors](LICENSES/HAP-python-AUTHORS.txt). The receiver adapts this code. | [HAP-python notices and Apache 2.0](LICENSES/HAP-python-LICENSE.txt) |
| [SRP code](ap2/pairing/srp.py) | Portions match [pyhomekit pairing code](https://github.com/henridwyer/pyhomekit/blob/cf5c610d672e1ccc23b25e3178f7452c19e3587a/pyhomekit/pairing.py#L151-L167). Copyright 2017 Henri Dwyer. | [MIT](LICENSES/pyhomekit-MIT.txt) |

The comparison links document matching portions. They do not establish the exact revision originally used. The two GPL v2 headers do not expressly authorize later versions. If GPL v2 alone applies and those modules and Apache 2.0 code form a combined work, [license compatibility](https://www.apache.org/licenses/GPL-compatibility.html) requires resolution before distribution.

## Before redistribution

Confirm rights for the upstream source, documentation, embedded key material and protocol implementations, including earlier versions in the Git history. Resolve any incompatible terms or replace affected code. Keep applicable notices and change records.

A portable build also distributes Python, Qt for Python, FFmpeg and other libraries. The [tested dependency list](requirements-windows-tested.txt) is a development reference. Each build needs its own review of linked libraries, notices, corresponding sources and replacement rights. The texts here cover the listed source components only.

AirPlay and FairPlay are trademarks of Apple Inc. AirLink is independent of Apple. References to third-party names describe compatibility or provenance.
