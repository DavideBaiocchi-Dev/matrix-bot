# Immagine ufficiale Playwright per Python: include Chromium + tutte le
# librerie di sistema necessarie (niente apt/sudo da gestire su Render).
# La versione DEVE combaciare con playwright in requirements.txt (1.60.0).
FROM mcr.microsoft.com/playwright/python:v1.60.0-noble

WORKDIR /app

# ffmpeg: necessario per la riproduzione audio nelle call vocali (comando "neo metti")
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*

# Installa le dipendenze Python
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Assicura che il browser Chromium sia presente per questa versione
RUN python -m playwright install chromium

# Copia il resto del bot
COPY . .

# Avvio del bot
CMD ["python", "main.py"]
