# Contributing

Bug reports, ideas and pull requests are welcome. For anything bigger than a small fix, please open an issue first.

## Licence of your contribution

This project is [dual licensed](COMMERCIAL-LICENSE.md), which only works if every part of it can be offered under both
licences. By submitting a contribution, you agree that:

- you wrote it, or have the right to submit it on these terms
- it is licensed to the project and its users under the AGPL-3.0-only
- you also grant Roving Ronin a perpetual, worldwide, non-exclusive, royalty-free, irrevocable licence to use, change,
  distribute and sublicense it under other terms, including commercial licences.

You keep the copyright in your work. If you can't agree to this, please open an issue describing the change instead.

Don't paste in code from other projects without saying so. MIT, BSD and Apache-2.0 code can usually be used with credit;
GPL and AGPL code from others can't, because it couldn't be offered commercially.

## Never share real history

Home Assistant backups and databases hold passwords, tokens and your household's movements. Never add one to an issue,
a pull request or a test. Test data must be made up.

## Checks

```bash
uv venv -p 3.14 && . .venv/bin/activate
uv pip install -r requirements_test.txt ruff
python -m pytest -q
ruff check .
```
