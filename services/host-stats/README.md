# host-stats

Reports the CPU and RAM of the whole Windows machine to Nano's System panel. The desktop app
starts it. In Docker the `api` only sees Docker's VM, so without this the panel leaves CPU and RAM out. GPU and VRAM do not need it.

The desktop app starts it and stops it on Quit, using pc-control's Python. To use Nano in the browser
only, start it in the background (PowerShell, repo root; any Python 3.10+, no packages):

```powershell
Start-Process pythonw -ArgumentList '"services\host-stats\host_stats.py"'
```

Check it: `curl http://127.0.0.1:8090/`. It listens on this machine only. Stop it by ending the
`pythonw` process that runs `host_stats.py`.

To start it at every sign-in, put a shortcut to that same command in the Startup folder
(`Win+R`, `shell:startup`). Delete the shortcut to undo it.
