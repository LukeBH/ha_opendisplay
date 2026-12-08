# Working on this repository

Home Assistant custom integration `opendisplay_gallery` (HACS). The code is in `custom_components/opendisplay_gallery/`, the tests in `tests/`.

## How changes are delivered

For every change the user asks for:

1. Work on a `claude/...` branch, starting from the latest `main`.
2. Raise the version when the change should reach HACS users. Use a patch version for fixes and a minor version for features. Update it in all three places: `manifest.json` (`version`), `const.py` (`VERSION`) and `CARD_VERSION` in `frontend/opendisplay-gallery-card.js`.
3. Run `pytest` and make sure it passes.
4. Commit, push, and **open a pull request** without asking first.
5. Wait for the *Tests* workflow on the pull request to pass. Fix the code if it fails.
6. **Ask the user whether to merge.** Only merge after they say yes, using a squash merge. Never merge without their go-ahead.

After a merge, the *Release* workflow publishes `vX.Y.Z` from `manifest.json`, which HACS shows as the version.

## Testing

```bash
pip install -r requirements_test.txt
pytest
```
