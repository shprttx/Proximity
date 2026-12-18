# Security Policy / Политика безопасности

## Supported Versions / Поддерживаемые версии

Security updates and bug fixes are provided only for the latest release of **Proximity**.  
Обновления безопасности и исправления ошибок выпускаются только для последней актуальной версии **Proximity**.

| Version | Supported |
| ------- | ------------------ |
| Latest release (через автообновление или [Releases](https://github.com)) | :white_check_mark: |
| Older versions / Устаревшие версии | :x: |

---

## Security Architecture / Безопасность приложения

* **No Traffic Interception by Launcher:** Proximity acts strictly as a GUI launcher. It does not create its own VPN tunnel and does not route or collect your network traffic.
* **Update Integrity (SHA-256):** Before applying any self-update, Proximity verifies the downloaded executable's SHA-256 checksum against `update.json` and aborts the update on any mismatch.
* **Antivirus False Positives:** Built-in DPI bypass engines (`ZPRTX`, `zapret`) rely on the legitimate **WinDivert** packet-filtering driver, which requires Administrator privileges and may trigger false-positive heuristics in antivirus software. Always download Proximity exclusively from this official repository.

---

## Reporting a Vulnerability / Сообщить об уязвимости

If you discover a security vulnerability in `Proximity.py`, the auto-update mechanism, or bundled scripts, **please do not open a public Issue**.  
Если вы обнаружили уязвимость в коде Proximity или в механизме автообновления, **пожалуйста, не создавайте публичный Issue**.

Instead, report it privately via GitHub:
1. Go to the **[Security](https://github.com)** tab of this repository.
2. Click **"Report a vulnerability"** (Private vulnerability reporting).
3. Describe the issue and steps to reproduce it.

You will receive a response as soon as the report is reviewed. For vulnerabilities in third-party bundled tools (`Happ`, `Cloudflare WARP`, `zapret`, `TG WS Proxy`, `WinDivert`), please report them directly to their respective authors.
