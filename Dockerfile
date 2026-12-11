FROM node:22-bookworm-slim AS player
WORKDIR /player
RUN npm install --ignore-scripts --no-audit --no-fund --save-exact hls.js@1.7.4 country-flag-emoji-polyfill@0.1.10

FROM python:3.12-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates && rm -rf /var/lib/apt/lists/* \
    && ffmpeg -version \
    && ffmpeg -hide_banner -protocols | grep -qw rtmps \
    && test -s /etc/ssl/certs/ca-certificates.crt
WORKDIR /app
COPY requirements.txt VERSION ./
RUN pip install --no-cache-dir -r requirements.txt
RUN groupadd -g 10001 panel && useradd -u 10001 -g panel -M panel && mkdir -p /data && chown panel:panel /data
COPY --chown=panel:panel app.py branding.py domain_state.py domain_review.py public_site.py site_content.py portal.py cluster.py billing.py telegram_payments.py miniapp.py telegram_bot.py relay_engine.py traffic_stats.py prepare_assets.py error_notices.py worker.py node_agent.py diagnostics.py platform_chat.py .
COPY --chown=panel:panel templates/ templates/
COPY --chown=panel:panel tests/ tests/
COPY --chown=panel:panel static/ static/
COPY --from=player --chown=panel:panel /player/node_modules/hls.js/dist/hls.min.js /app/static/hls.min.js
# Ship the flag-only webfont locally (including its upstream license).
COPY --from=player --chown=panel:panel /player/node_modules/country-flag-emoji-polyfill/dist/TwemojiCountryFlags.woff2 /app/static/fonts/TwemojiCountryFlags.woff2
COPY --from=player --chown=panel:panel /player/node_modules/country-flag-emoji-polyfill/LICENSE* /app/static/fonts/flag-licenses/
RUN python prepare_assets.py
USER panel
EXPOSE 8080
CMD ["python", "-u", "app.py"]
