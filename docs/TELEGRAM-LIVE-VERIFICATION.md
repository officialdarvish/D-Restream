# Controlled Telegram verification — no production changes
## Why Mini App returns 404
Current main installs GET /telegram/miniapp and POST /api/telegram/miniapp/overview. Both deliberately return 404 unless TELEGRAM_MINIAPP_ENABLED is exactly 1. A public 404 alone cannot establish installed commit, effective process configuration or proxy behavior. compose.yaml supplies .env to panel. On the authorized host, in its existing compose directory, operator may run the following read-only checks; do not dump the full environment or token:
```sh
git rev-parse HEAD
docker compose exec -T panel python -c 'import os; print("miniapp_flag_enabled:", os.getenv("TELEGRAM_MINIAPP_ENABLED") == "1"); print("miniapp_module_present:", os.path.isfile("/app/miniapp.py"))'
curl -sS -o /dev/null -w 'local status: %{http_code}\n' http://127.0.0.1:8080/telegram/miniapp
curl -sS -o /dev/null -w 'public status: %{http_code}\n' https://servicegaming.ir/telegram/miniapp
```
If local 200 and public 404, inspect existing proxy routing read-only. If module is missing or installed source differs, verify deployed image digest vs release; if module present and flag false, deliberate disabled behavior is expected. No restart, rollout, flag change, worker, OBS, DNS or proxy change in this PR.
## Prerequisites for actual Telegram testing
Separate owner-authorized test bot (token provisioned by operator into test environment, never shared here), separate HTTPS test instance with matching origin policy (exact servicegaming.ir origin is intentionally enforced on production; use an explicitly reviewed test build/config, not disable the production origin check), disposable database, one linked customer, one distinct linked customer, one unlinked Telegram account, one owner test account; Android and iOS Telegram clients plus Telegram Web. BotFather setup and Telegram SDK origin must be verified by authorized operator. No production customer contact, no production account data copied, no real financial actions.
## Acceptance matrix — real device evidence pending
- Linked and unlinked /start and /support: exact approved direct link and explicit no ticket/number warning.
- Linked customer: private ticket topic, text, preview, confirm twice, one reference, owner response twice, customer reads, other customer cannot read either body, owner close, customer cannot reply after close. Record sanitized screenshots and generated test IDs only.
- Android / iOS / Web separately: private bot launch, linked/other/unlinked user, expired signed initData, connection error and retry, back navigation, six views, long/empty values, no horizontal overflow. Compare actual account's subscription, base quota used/total/remaining, scoped grants, usage, orders and receipt status with same panel account. Missing telemetry distinct from zero. Do not copy tokens or account details into logs.
- Automated evidence: same disposable account actual signed endpoint against portal quota/usage and transaction/traffic pages, mocked bot transport, simulated SDK browser. Not evidence of native Telegram or live host installation.
- Stars is a separate release gate (TELEGRAM-STARS-GATE.md). No enablement. Approved XTR prices and terms, immutable quote and transactional charge ledger, one activation for replay/concurrency, failure/recovery, payment support, refunds, and separate official Telegram test environment all required. Existing web payments untouched.
