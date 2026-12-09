#!/usr/bin/env python3
"""
Mobile Portfolio Terminal Builder & Client-Side AES-256-GCM Encryptor.

Reads the local desktop Master Portfolio Monitor HTML (`dashboard.html`),
enhances its CSS/HTML for responsive iPhone/mobile viewing (touch-scrolling tables,
stacked charts, clean viewport fit), and encrypts the entire page client-side
with PBKDF2-SHA256 (250,000 iterations) + AES-256-GCM into `index.html` for
safe private hosting on GitHub Pages.
"""

import argparse
import base64
import hashlib
import html
import os
import re
import secrets
import subprocess
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_SRC = Path("/Users/johnking/Desktop/A.I./porfolio review/master_portfolio_manager/dashboard.html")
PASSPHRASE_FILE = BASE_DIR / ".passphrase.local"
SWIFT_SRC = BASE_DIR / "encrypt_gcm.swift"
AES_BIN = BASE_DIR / ".aesgcm"
PBKDF2_ITERS = 250_000

MOBILE_CSS = """
  /* Mobile & Touch Responsive Overrides */
  .table-scroll { width:100%; overflow-x:auto; -webkit-overflow-scrolling:touch; }
  .table-scroll table { min-width:760px; }
  .table-scroll-sm table { min-width:520px; }
  @media (max-width:650px) {
    .topbar { padding:10px 12px; gap:8px; }
    .brand-title { font-size:11.5px; }
    .sw-btn { padding:6px 10px; font-size:10.5px; }
    .wrap { padding:10px 10px 32px; }
    .kpi { padding:10px 11px; }
    .kpi-val { font-size:17px; }
    .panel { padding:11px 12px; }
    .donut-wrap { flex-direction:column; align-items:flex-start; }
    .donut-svg { width:136px; height:136px; }
    .mover-grid { grid-template-columns:1fr; }
    .search-in { width:100%; min-width:120px; }
  }
"""


def make_mobile_responsive(raw_html: str) -> str:
    """Inject mobile viewport/apple-web-app tags, responsive CSS, and table scroll wrappers."""
    out = raw_html

    # Add iOS home-screen meta tags right after viewport meta
    ios_meta = (
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />\n'
        '<meta name="apple-mobile-web-app-capable" content="yes" />\n'
        '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />\n'
        '<meta name="robots" content="noindex,nofollow" />'
    )
    out = out.replace('<meta name="viewport" content="width=device-width, initial-scale=1" />', ios_meta, 1)

    # Inject responsive CSS before </style>
    if "/* Mobile & Touch Responsive Overrides */" not in out:
        out = out.replace("</style>", MOBILE_CSS + "\n</style>", 1)

    # Wrap tables cleanly in .table-scroll / .table-scroll-sm if not already wrapped
    if 'class="table-scroll' not in out:
        # Filings tables (2 of them)
        out = re.sub(
            r'(<table\b(?![^>]*id=)[^>]*>.*?</table>)',
            r'<div class="table-scroll table-scroll-sm">\1</div>',
            out,
            flags=re.S,
        )
        # Main holdings tables (#myTable and #momTable)
        out = re.sub(
            r'(<table id="(?:myTable|momTable)">.*?</table>)',
            r'<div class="table-scroll">\1</div>',
            out,
            flags=re.S,
        )

    return out


def ensure_aes_binary() -> Path:
    if not AES_BIN.exists() or AES_BIN.stat().st_mtime < SWIFT_SRC.stat().st_mtime:
        subprocess.run(
            ["swiftc", "-O", str(SWIFT_SRC), "-o", str(AES_BIN)],
            check=True,
        )
    return AES_BIN


def get_or_create_passphrase() -> str:
    env_pw = os.environ.get("PORTFOLIO_PASSPHRASE", "").strip()
    if env_pw:
        return env_pw
    if PASSPHRASE_FILE.exists():
        pw = PASSPHRASE_FILE.read_text(encoding="utf-8").strip()
        if pw:
            return pw
    words = ["Alpha", "Beacon", "Capital", "Delta", "Emerald", "Falcon", "Granite", "Harbor", "Summit", "Vertex"]
    pw = f"{secrets.choice(words)}-{secrets.randbelow(9000)+1000}-{secrets.choice(words)}-{secrets.token_hex(2).upper()}"
    PASSPHRASE_FILE.write_text(pw + "\n", encoding="utf-8")
    os.chmod(PASSPHRASE_FILE, 0o600)
    return pw


def encrypt_payload(plaintext: bytes, passphrase: str) -> tuple[str, str, str]:
    """Return (salt_b64, iv_b64, cipher_with_tag_b64) compatible with Web Crypto AES-GCM."""
    salt = secrets.token_bytes(16)
    iv = secrets.token_bytes(12)
    key = hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, PBKDF2_ITERS, dklen=32)

    # Prefer pure-Python cryptography (used in GitHub Actions Linux); fallback to macOS Swift binary
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        aesgcm = AESGCM(key)
        cipher_bytes = aesgcm.encrypt(iv, plaintext, None)
        if aesgcm.decrypt(iv, cipher_bytes, None) != plaintext:
            raise RuntimeError("AES-GCM round-trip verification failed")
        return (
            base64.b64encode(salt).decode("ascii"),
            base64.b64encode(iv).decode("ascii"),
            base64.b64encode(cipher_bytes).decode("ascii"),
        )
    except ImportError:
        pass

    aes_bin = ensure_aes_binary()
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        in_p = tmp_path / "plain.html"
        out_p = tmp_path / "enc.bin"
        dec_p = tmp_path / "dec.html"
        in_p.write_bytes(plaintext)

        subprocess.run(
            [str(aes_bin), "encrypt", key.hex(), iv.hex(), str(in_p), str(out_p)],
            check=True,
        )
        # Round-trip verification
        subprocess.run(
            [str(aes_bin), "decrypt", key.hex(), iv.hex(), str(out_p), str(dec_p)],
            check=True,
        )
        if dec_p.read_bytes() != plaintext:
            raise RuntimeError("AES-GCM round-trip verification failed")

        cipher_bytes = out_p.read_bytes()

    return (
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(iv).decode("ascii"),
        base64.b64encode(cipher_bytes).decode("ascii"),
    )


def build_lock_html(salt_b64: str, iv_b64: str, cipher_b64: str, synced_label: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
<meta name="apple-mobile-web-app-capable" content="yes" />
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
<meta name="robots" content="noindex,nofollow" />
<title>PORTFOLIO TERMINAL // LOCKED</title>
<style>
  :root {{
    --bg: #05070a; --panel: #0c1017; --border: #1c2432;
    --text: #e4eaf4; --muted: #7c8aa5; --amber: #ff9900; --neg: #ff3d57; --pos: #00c853;
  }}
  * {{ box-sizing: border-box; }}
  html, body {{ margin:0; min-height:100%; background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,'Inter','Segoe UI',sans-serif; }}
  body {{ display:flex; align-items:center; justify-content:center; padding:20px; }}
  .mono {{ font-family:'SF Mono','JetBrains Mono','Menlo','Consolas',monospace; font-variant-numeric:tabular-nums; }}
  .card {{ width:100%; max-width:400px; background:var(--panel); border:1px solid var(--border); padding:24px 22px; }}
  .brand {{ display:flex; align-items:center; gap:10px; margin-bottom:14px; }}
  .badge {{ background:var(--amber); color:#05070a; font-weight:800; font-size:10.5px; padding:3px 7px; letter-spacing:0.8px; }}
  .title {{ font-weight:700; font-size:13px; letter-spacing:0.7px; color:#fff; }}
  .sub {{ font-size:12px; color:var(--muted); margin-bottom:18px; line-height:1.45; }}
  label {{ display:block; font-size:10px; font-weight:700; letter-spacing:0.8px; color:var(--amber); margin-bottom:6px; }}
  input[type="password"] {{
    width:100%; background:#070a10; border:1px solid var(--border); color:var(--text);
    padding:12px 12px; font-size:15px; outline:none; border-radius:0; -webkit-appearance:none;
  }}
  input[type="password"]:focus {{ border-color:var(--amber); }}
  .remember {{ display:flex; align-items:center; gap:8px; margin:12px 0 16px; font-size:12px; color:var(--muted); cursor:pointer; user-select:none; }}
  .remember input {{ accent-color:var(--amber); width:16px; height:16px; }}
  .btn {{
    width:100%; background:var(--amber); color:#05070a; border:0; padding:12px;
    font-size:12px; font-weight:800; letter-spacing:0.8px; cursor:pointer; border-radius:0;
  }}
  .btn:disabled {{ opacity:0.6; cursor:wait; }}
  .err {{ margin-top:12px; font-size:12px; color:var(--neg); min-height:16px; }}
  .foot {{ margin-top:16px; padding-top:12px; border-top:1px solid var(--border); display:flex; justify-content:space-between; font-size:10.5px; color:var(--muted); }}
</style>
</head>
<body>
  <div class="card">
    <div class="brand">
      <span class="badge mono">ENCRYPTED</span>
      <span class="title mono">MASTER PORTFOLIO TERMINAL</span>
    </div>
    <div class="sub">Client-side AES-256-GCM protected snapshot. Data is decrypted locally in your browser memory and never stored unencrypted on the server.</div>
    <form id="unlockForm">
      <input type="text" name="username" autocomplete="username" value="jlk610-portfolio" style="position:absolute;opacity:0;pointer-events:none;height:0;width:0" tabindex="-1" />
      <label class="mono" for="pwInput">TERMINAL PASSPHRASE</label>
      <input id="pwInput" name="password" type="password" autocomplete="current-password" placeholder="Enter passphrase..." required autofocus />
      <label class="remember">
        <input id="remChk" type="checkbox" />
        <span>Remember passphrase on this device</span>
      </label>
      <button id="unlockBtn" class="btn mono" type="submit">UNLOCK TERMINAL</button>
    </form>
    <div id="errBox" class="err mono"></div>
    <div class="foot mono">
      <span>AES-256-GCM / PBKDF2</span>
      <span>SYNCED {html.escape(synced_label)}</span>
    </div>
  </div>
<script>
const ENC_PAYLOAD = {{
  iters: {PBKDF2_ITERS},
  salt: "{salt_b64}",
  iv: "{iv_b64}",
  ct: "{cipher_b64}"
}};

function b64ToBytes(b64) {{
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}}

async function tryDecrypt(passphrase) {{
  const enc = new TextEncoder();
  const keyMat = await window.crypto.subtle.importKey(
    'raw',
    enc.encode(passphrase),
    'PBKDF2',
    false,
    ['deriveKey']
  );
  const aesKey = await window.crypto.subtle.deriveKey(
    {{ name: 'PBKDF2', salt: b64ToBytes(ENC_PAYLOAD.salt), iterations: ENC_PAYLOAD.iters, hash: 'SHA-256' }},
    keyMat,
    {{ name: 'AES-GCM', length: 256 }},
    false,
    ['decrypt']
  );
  const plainBuf = await window.crypto.subtle.decrypt(
    {{ name: 'AES-GCM', iv: b64ToBytes(ENC_PAYLOAD.iv) }},
    aesKey,
    b64ToBytes(ENC_PAYLOAD.ct)
  );
  return new TextDecoder().decode(plainBuf);
}}

async function unlockWith(pw, persist) {{
  const err = document.getElementById('errBox');
  const btn = document.getElementById('unlockBtn');
  err.textContent = '';
  btn.disabled = true;
  btn.textContent = 'DECRYPTING...';
  try {{
    const htmlStr = await tryDecrypt(pw);
    if (persist) {{
      localStorage.setItem('mpm_mobile_pw_v1', pw);
    }} else {{
      localStorage.removeItem('mpm_mobile_pw_v1');
    }}
    document.open();
    document.write(htmlStr);
    document.close();
  }} catch (e) {{
    localStorage.removeItem('mpm_mobile_pw_v1');
    err.textContent = 'Invalid passphrase or corrupted payload.';
    btn.disabled = false;
    btn.textContent = 'UNLOCK TERMINAL';
  }}
}}

document.getElementById('unlockForm').addEventListener('submit', async (ev) => {{
  ev.preventDefault();
  const pw = document.getElementById('pwInput').value;
  const rem = document.getElementById('remChk').checked;
  if (pw) await unlockWith(pw, rem);
}});

(async () => {{
  const saved = localStorage.getItem('mpm_mobile_pw_v1');
  if (saved) {{
    document.getElementById('pwInput').value = saved;
    document.getElementById('remChk').checked = true;
    await unlockWith(saved, true);
  }}
}})();
</script>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Build encrypted mobile GitHub Pages dashboard.")
    parser.add_argument("--input", type=Path, default=DEFAULT_SRC, help="Path to local dashboard.html")
    parser.add_argument("--output", type=Path, default=BASE_DIR / "index.html", help="Output encrypted HTML path")
    args = parser.parse_args()

    raw_html = args.input.read_text(encoding="utf-8")
    m = re.search(r"SYNCED\s+([^<]+)<", raw_html)
    synced_label = m.group(1).strip() if m else "LIVE"

    mobile_html = make_mobile_responsive(raw_html)
    passphrase = get_or_create_passphrase()
    salt_b64, iv_b64, cipher_b64 = encrypt_payload(mobile_html.encode("utf-8"), passphrase)
    locked_html = build_lock_html(salt_b64, iv_b64, cipher_b64, synced_label)
    args.output.write_text(locked_html, encoding="utf-8")
    print(f"[portfolio-terminal] Built encrypted mobile index.html ({args.output.stat().st_size:,} bytes) | Synced={synced_label}")


if __name__ == "__main__":
    main()
