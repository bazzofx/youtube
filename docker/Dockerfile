# Runtime for the review page and its video builders: Python, ffmpeg and PowerShell.
# The scripts themselves come from the project folder mounted at /project, so the container and the
# skills on the PC always use the same builders.
FROM python:3.12-slim-trixie AS pwsh
ARG PWSH=7.7.1
ARG TARGETARCH
RUN set -eux; \
    case "${TARGETARCH:-amd64}" in \
      amd64) arch=x64;   sum=a65a8c81e51dbc4d4f492c737b0a0c635444107748bfb470b04819932dde79eb ;; \
      arm64) arch=arm64; sum=e406d329edfec0a7c14b97acfce69c58365a4c709c8b682f1b4f71c0988d8ea1 ;; \
      *) exit 1 ;; \
    esac; \
    python -c "import sys, urllib.request as u; u.urlretrieve(sys.argv[1], '/pwsh.tgz')" \
      "https://github.com/PowerShell/PowerShell/releases/download/v${PWSH}/powershell-${PWSH}-linux-${arch}.tar.gz"; \
    echo "${sum}  /pwsh.tgz" | sha256sum -c -; \
    mkdir /opt/pwsh; tar -xzf /pwsh.tgz -C /opt/pwsh; chmod 755 /opt/pwsh/pwsh

FROM python:3.12-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && apt-get clean
RUN pip install --no-cache-dir gunicorn==27.0.1 openpyxl==3.1.5
COPY --from=pwsh /opt/pwsh /opt/pwsh
RUN ln -s /opt/pwsh/pwsh /usr/local/bin/pwsh

ENV HOME=/tmp PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONIOENCODING=utf-8 PYTHONPATH=/project/_tools/reviewUI \
    DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1 POWERSHELL_TELEMETRY_OPTOUT=1 POWERSHELL_UPDATECHECK=Off

WORKDIR /tmp
EXPOSE 8790
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8790/health', timeout=4)"]

# umask 000: files made here stay editable from Windows over the network share.
# One worker on purpose: the list of videos being made lives in its memory.
CMD ["sh", "-c", "umask 000 && exec gunicorn wsgi:app --bind 0.0.0.0:8790 --workers 1 --worker-class gthread --threads 16 --timeout 120 --graceful-timeout 15 --umask 0 --worker-tmp-dir /tmp"]
