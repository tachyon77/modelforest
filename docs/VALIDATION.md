# Validation record — v0.2

- `python -m unittest discover -s tests -v`: 33 tests passed.
- Added checks for automatic length beyond three reviews, explicit round ceilings, call limits in auto mode, and CLI override of a numeric config ceiling.
- The offline demo uses canned fixtures; it does not establish answer quality.
- Native provider contracts use fixtures. No paid API calls have been made.
