FROM hub.rat.dev/library/python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DEFAULT_TIMEOUT=300 \
    PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple

WORKDIR /app

RUN sed -i "s|http://deb.debian.org/debian|https://mirrors.tuna.tsinghua.edu.cn/debian|g" /etc/apt/sources.list.d/debian.sources \
    && sed -i "s|http://deb.debian.org/debian-security|https://mirrors.tuna.tsinghua.edu.cn/debian-security|g" /etc/apt/sources.list.d/debian.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
    libnss3 libatk-bridge2.0-0 libgtk-3-0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 \
    libgbm1 libasound2 libpangocairo-1.0-0 fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies first for better layer caching.
COPY requirements.txt /app/requirements.txt
RUN printf "chromadb==0.6.3\n" > /tmp/constraints.txt \
    && python -c "from pathlib import Path; src=Path('/app/requirements.txt'); dst=Path('/tmp/requirements.no_torch.txt'); lines=src.read_text(encoding='utf-8').splitlines(); out=[ln for ln in lines if (not ln.strip()) or ln.strip().startswith('#') or (not ln.strip().lower().startswith('torch'))]; dst.write_text('\n'.join(out)+'\n', encoding='utf-8')" \
    && pip install --no-cache-dir torch==2.5.1 \
    && pip install --no-cache-dir -r /tmp/requirements.no_torch.txt -c /tmp/constraints.txt \
    && pip install --no-cache-dir playwright \
    && python -m playwright install chromium

# Copy project source code.
COPY . /app

EXPOSE 8000

CMD ["uvicorn", "web.server:app", "--host", "0.0.0.0", "--port", "8000"]
