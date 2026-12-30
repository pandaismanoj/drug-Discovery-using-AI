# AI drug-discovery agent

A combined supervisor/sub-agent scaffold for offline molecular screening and
LLM-assisted planning.

## Quickstart

```bash
pip install -r requirements.txt

python run.py screen \
  --smiles "CC(=O)Oc1ccccc1C(=O)O" \
  --smiles "O=C1C=CC(=O)C=C1" \
  --target ADRA1B

python run.py eval
python run.py report
```

Set `LLM_API_KEY` for the supervisor:

```bash
export LLM_API_KEY=...
export LLM_MODEL=gpt-4.1-mini
python run.py ask "Screen propranolol as a starting point for ADRB1"
```

External hooks use `STRUCTURE_CMD`, `DOCK_CMD`, and `RETRO_CMD`. Each command
receives JSON on stdin and must return one JSON object on stdout.

## Android client

The `android-app/` directory is a native Android client for the Python agent.
Start the backend from the repository root:

```bash
pip install -r requirements.txt
python api_server.py --host 127.0.0.1 --port 8000
```

Open `android-app/` in Android Code Studio (or Android Studio), build and run
the `app` configuration. The emulator's default backend URL is
`http://10.0.2.2:8000`, which reaches the development machine. On a physical
device, set the app's server URL to the computer's LAN address and start the
backend with `--host 0.0.0.0`; use a trusted private network and do not expose
this unauthenticated development API to the public internet.

The app sends SMILES to `POST /screen` and displays the agent's screening
report. The API also provides `GET /health`. It is a local development bridge,
not a production service.

The result is decision support only. External models are not configured,
ADMET values are surrogate estimates, and candidates require wet-lab
validation and human sign-off.