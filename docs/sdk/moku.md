# A Moku with the official SDK

A lab's Moku can be worked with the manufacturer's own Python package, `moku`, as at the device: code written
against a Moku runs unchanged but for its address, and every call goes through the lab. `m.moku(device)` gives
the keyword arguments for any of the package's instruments, `MultiInstrument` and `Moku`, on the Moku `device` of
the machine in the block:

```python
import sys
from moku.instruments import SpectrumAnalyzer
from qupai_lab import Lab

lab = Lab.from_env()
with lab.machine(sys.argv[1]) as m:
    with SpectrumAnalyzer(**m.moku("moku")) as sa:   # hands the Moku back at the block's end
        sa.set_span(frequency1=0, frequency2=10e6)
        spectrum = sa.get_data()
    lab.save("data/spectrum.json", spectrum)
```

`MultiInstrument(**m.moku("moku"), platform_id=4)` and its `set_instrument` work the same way. The package talks to
a local stand-in for the Moku that `m.moku()` starts in this process (`qupai_lab.moku_forward`, one per device, until
the block ends): it passes every call on to `<QUPAI_LAB_URL>/v1/moku/<machine>/<device>/api/…`, where InstruCore
answers that Moku's own HTTP API behind its checks, with this `Lab`'s key, script header and user agent, and hands
back the lab's answer. `<machine>` is the machine in the block by its public id, as `lab.machines()` lists it: the
live machine, or the simulated copy the block holds, so the same script reaches the copy in a rehearsal and the live
Moku in a run. Every version of the package works through it, whatever it does with its address and headers: 4.3.0.1
(MokuOS 4.0.1 to 4.3) and 4.4.0.0 (MokuOS 4.4 on), whose fast transport keeps only the host and port it is given and
sends only its own `Moku-Client-Key`. Pick the version the device needs (`pip install moku==4.4.0.0` in the project
for a MokuOS 4.4 Moku); InstruCore 0.27.1 or later takes 4.4's calls. `m.moku()` answers:

| Argument | Value |
| --- | --- |
| `ip` | `127.0.0.1:<port>`, the local stand-in |
| `manage_bitstreams` | `False`: the package uploads no FPGA bitstreams (4.3), since InstruCore uploads what the Moku lacks at the lab PC. 4.4 has no such argument and reads the environment instead, so `m.moku()` also sets `MOKU_API_DISABLE_BITSTREAM_MANAGEMENT=1` in the script's environment |
| `session_trust_env`, `session_proxies` | `False` and `{}`: the package's `requests` session reaches 127.0.0.1 directly, whatever proxy the environment names |

- **The lab checks every call** as it checks this SDK's. The key tells the lab whose calls they are, so they belong
  to whatever this `Lab` holds: the block's copy, or a run's live machine. Reads pass; writes need the hold, and on a
  live machine the lab's limits and the member's approval. The package raises its own exceptions
  (`moku.exceptions.MokuException` and its kinds), never `LabError`.
- **The platform's `429`.** The package does not wait and ask again itself. The gateway's own `429` never reached
  the lab, so the stand-in waits for its `Retry-After` and sends the call again while the waits fit in 20 s, under
  the package's own read timeout (30 s by default), and while the package still waits for the answer. Otherwise
  (a minute's `Retry-After`) the package gets the refusal in the Moku's envelope, `RATE`, and raises it: `rate-limited
  by the platform (Too many requests from this address; retry in a minute): this call of the moku package did not
  reach the lab; the platform asks to wait 1 min`, said once on stderr. Any other `429` reaches the package as it
  came.
- **Ownership.** Each instrument's constructor claims the Moku (`claim_ownership`); the lab grants it only while
  this key holds the machine, and `force_connect` takes the Moku from no one. Hand it back with
  `relinquish_ownership()`, or with a `with` block as above.
- **The lab keeps the record.** InstruCore records every call of the package. The `record` file and the manifest's
  `calls` count this SDK's own calls only; the manifest's `official_sdk` (and `changes.json`, when there is any)
  names each device worked this way: `package`, `version`, `machine`, `device`.
- **Its writes are changes.** Each answer of the lab lists the writes it made (`instrucore.writes`), and
  `lab.changes()` lists them with this SDK's own, under the instrument's role, so a rehearsal's `changes.json` lets
  a live run make them. A lab whose InstruCore is older than 0.26.2 lists none: that is said once on stderr,
  `official_sdk` gets `"writes_listed": false`, and a live run of such a script is refused at its first write.
- **Any lab address.** The stand-in makes the calls, so the lab may be at an http or an https address (an address
  that is neither raises `LabError` `INVALID_URL`). A lab that does not answer reaches the package as a refusal in
  the Moku's envelope, code `LAB_UNREACHABLE`, which says whether the call may have been done. A machine's and a device's id are letters, digits, `_` and `-`
  (`INVALID_MACHINE`, `INVALID_DEVICE` otherwise).
- **Streams, through the lab too** (InstruCore's Moku plugin 1.7.0 on). `start_streaming`, `get_stream_status` and
  `stop_streaming` are calls like any other. `get_stream_data` and `stream_to_file` run Liquid Instruments' `mokucli`
  on this computer against the address the package gives it, which is the stand-in: mokucli reads
  `GET /api/v2/render` (the device's render graph) and then `POST /api/v2/get_chunk`, and the stand-in passes both on
  and their answers back as they came (a chunk's bytes, an empty chunk, and a refusal with its own status, so that
  mokucli stops rather than writing it into its file). So a script streams unchanged, at the device or here.
  - **This computer needs `mokucli`** (at least 4.0.1): the package's `start_streaming` runs `mokucli --version`
    first and refuses without it, and `import moku` warns when it cannot find it. A QuPai lab workstation has it;
    anywhere else, install it from Liquid Instruments' utilities page, or set `MOKU_CLI_PATH`.
  - **A stream is read only in the hold that started it,** and ends with the hold (the lab stops it when the block
    ends or the package hands the Moku back). A chunk is read once.
  - **The rate:** every chunk crosses the network between here and the lab PC, which sets the rate a stream keeps up
    with. Low and moderate rates fit; a Moku's full rate (a Moku:Pro streams up to 10 MSa/s on its own Ethernet)
    needs the script at the lab PC, with `Lab(url, key)` there.
  - A lab whose Moku plugin is older than 1.7.0 refuses these calls (`NOT_OFFERED`, in the package's exception).
- The package's other arguments keep their defaults and may be given beside: `SpectrumAnalyzer(**m.moku("moku"),
  read_timeout=60)`. The lab needs an InstruCore that offers `/v1/moku/<machine>/<device>`; an older one answers `404`, which
  the package reports as "Method not found".

`moku` is not a dependency of `qupai-lab`: a QuPai sandbox has 4.3.0.1, and `pip install "qupai-lab[moku]"` installs
the newest 4.3 or 4.4 (MIT), keeping one already there. Use 4.4 with a Moku on MokuOS 4.4 or later, 4.3.0.1 with an
older one. The tests run with 4.3.0.1 and with 4.4.0.0.
