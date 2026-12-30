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

The result is decision support only. External models are not configured,
ADMET values are surrogate estimates, and candidates require wet-lab
validation and human sign-off.