# Setup

Ensure you have Python and `uv` installed:

- https://www.python.org/downloads/
- https://docs.astral.sh/uv/

Install dependencies and create the virtual environment:

```text
uv sync
```

# Run Scripts

First run:

```text
uv run python load_codes.py
```

This will output 'codes.txt'.

Then run

```text
uv run python process_codes.py
```

to build the output folder with each outline and the central 'data.csv' file.