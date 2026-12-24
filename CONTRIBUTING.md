# Contributing to Tripnotes

Bug reports, fixes and improvements to the pipeline are welcome. Please open an issue before starting a large change, so we can agree on the approach first.

## Set up

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,punctuation]"
pytest
ruff check src tests docs
tripnotes example
```

The tests need no models. `tripnotes example` downloads about 620 MB of weights on its first run. Set `TRIPNOTES_MODELS` to keep them somewhere other than `~/.cache/tripnotes/models`.

## Keep personal material out

Travel photographs and recordings are personal, and so is everything derived from them.

- Never attach your own photographs, recordings, transcripts, `*.private.json` files or project folders to an issue or pull request. They can contain faces, locations, voices and conversations.
- Reproduce problems with the bundled example, or with files you make for the purpose, such as a synthetic image with a known EXIF block.
- Strip local paths and dates from logs before pasting them.
- New example material must follow the rules in the [example README](examples/lisboa-porto/README.md): no recognisable faces, metadata rebuilt from scratch, no GPS, and synthetic or specially written speech.

## Making a change

- Fix a problem in the stage that owns it. The [workflow diagram](docs/workflow.en.svg) shows which module does what.
- Add a test with every bug fix. Tests live in `tests/` and use small synthetic inputs.
- Run `tripnotes example` before and after the change and compare `output/lisboa-porto/review.private.json` and the spreads. Mention visible differences in the pull request.
- Follow the existing style. Add a comment only where the reason for the code is not obvious from the code itself.
- Keep pull requests focused on one change.

## Models and dependencies

- A new model needs a stable download URL, a pinned SHA-256 and a licence that allows use and redistribution of outputs. Add it to [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and to the table in the README.
- Prefer permissively licensed dependencies. Tripnotes avoids GPL and AGPL libraries.

## Diagrams

The workflow diagrams are drawn in [draw.io](https://www.drawio.com). Edit `docs/workflow.en.drawio` or `docs/workflow.zh-CN.drawio`, then export the SVG next to it. On macOS the command is `/Applications/draw.io.app/Contents/MacOS/draw.io`.

```sh
drawio --export --format svg --output docs/workflow.en.svg docs/workflow.en.drawio
```

Update both languages when the workflow changes.

## Licence

By contributing, you agree that your contribution is licensed under the [MIT licence](https://opensource.org/license/mit), so that Yue Li can release it under the project's licence ([LICENSE](LICENSE)) and use it in other products.
