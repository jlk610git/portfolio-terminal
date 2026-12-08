# Mobile Portfolio Terminal

Encrypted, mobile-responsive static mirror of your local **Master Portfolio Monitor** (`dashboard.html`) hosted on GitHub Pages.

- **Live Mobile URL:** https://jlk610git.github.io/portfolio-terminal/
- **Security Model:** Client-side **PBKDF2-SHA256** (250,000 iterations) + **AES-256-GCM** encryption via Web Crypto API. Even though GitHub Pages is served from a public repo on the GitHub Free plan, zero financial figures, holdings, or net worth data are stored unencrypted in Git or transmitted in plaintext.

## Quick Sync from Mac

Rebuild from the latest local `dashboard.html` and push to GitHub Pages:

```bash
bash "/Users/johnking/Desktop/A.I./Total Integration/portfolio-terminal/sync_mobile.sh" --skip-collect
```

Or run the full collector + re-encrypt + push in one step:

```bash
bash "/Users/johnking/Desktop/A.I./Total Integration/portfolio-terminal/sync_mobile.sh"
```

## Passphrase Management

- Local passphrase file (gitignored, `chmod 600`): `.passphrase.local`
- Override temporarily with `PORTFOLIO_PASSPHRASE="..." python3 encrypt_and_build.py` or edit `.passphrase.local` and re-run `sync_mobile.sh --skip-collect`.
- On iPhone Safari, enable **"Remember passphrase on this device"** (or save in iCloud Keychain / Face ID) and tap **Share -> Add to Home Screen** for a 1-tap native app experience.
