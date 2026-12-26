# NanoClaw Agent Container
# Runs Claude Agent SDK in isolated Linux VM with browser automation

# The Python MCP server uses an isolated runtime alongside the scientific tools.
FROM node:26-slim AS patents
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/patents/python
COPY patents-requirements.txt /tmp/patents-requirements.txt
RUN uv venv --managed-python --python 3.15 /opt/patents/venv && \
    uv pip sync --python /opt/patents/venv/bin/python --require-hashes --only-binary :all: /tmp/patents-requirements.txt

FROM node:26-slim AS fda
WORKDIR /fda
COPY fda-mcp/package*.json ./
RUN npm ci --ignore-scripts
COPY fda-mcp/tsconfig.json fda-mcp/fda-config.json fda-mcp/LICENSE ./
COPY fda-mcp/src ./src
RUN npm run build && npm prune --omit=dev --ignore-scripts

FROM node:26-slim
COPY --from=patents /opt/patents /opt/patents
COPY --from=fda /fda/build /opt/fda-default/build
COPY --from=fda /fda/node_modules /opt/fda-default/node_modules
COPY --from=fda /fda/package.json /fda/fda-config.json /fda/LICENSE /opt/fda-default/

# Install system dependencies for Chromium and PDF tools
RUN apt-get update && apt-get install -y \
    chromium \
    fonts-liberation \
    fonts-noto-cjk \
    fonts-noto-color-emoji \
    libgbm1 \
    libnss3 \
    libatk-bridge2.0-0 \
    libgtk-3-0 \
    libx11-xcb1 \
    libxcomposite1 \
    libxdamage1 \
    libxrandr2 \
    libasound2 \
    libpangocairo-1.0-0 \
    libcups2 \
    libdrm2 \
    libxshmfence1 \
    curl \
    git \
    poppler-utils \
    python3 \
    python3-pip \
    python3-venv \
    && rm -rf /var/lib/apt/lists/*

# Install Python scientific packages for compute/omics skills
RUN pip3 install --no-cache-dir --break-system-packages \
    beautifulsoup4 \
    numpy \
    pandas \
    scipy \
    scikit-learn \
    scikit-image \
    statsmodels \
    lifelines \
    matplotlib \
    seaborn \
    scanpy \
    anndata \
    squidpy \
    harmonypy \
    pydeseq2 \
    gseapy

# Set Chromium path for agent-browser
ENV AGENT_BROWSER_EXECUTABLE_PATH=/usr/bin/chromium
ENV PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium

# Install agent-browser and claude-code globally
RUN npm install -g agent-browser @anthropic-ai/claude-code

# Create app directory
WORKDIR /app

# Copy package files first for better caching
COPY agent-runner/package*.json ./

# Install dependencies
RUN npm ci

# Copy source code
COPY agent-runner/tsconfig.json ./
COPY agent-runner/src ./src

# Build TypeScript
RUN npm run build

# Install pdf-reader CLI
COPY skills/pdf-reader/pdf-reader /usr/local/bin/pdf-reader
RUN chmod +x /usr/local/bin/pdf-reader

# Pre-install pharma MCP server dependencies (native modules compiled for Linux)
# Shared node_modules used by all MCP servers at runtime via symlinks
RUN mkdir -p /opt/mcp-deps && cd /opt/mcp-deps && \
    npm init -y > /dev/null 2>&1 && \
    npm install --ignore-scripts \
      @modelcontextprotocol/sdk@1 \
      better-sqlite3@13 \
      axios@1 \
      adm-zip@0.6 \
      xlsx@0.18 \
      xml2js@0.6 \
      fast-xml-parser@5 \
      csv-parse@7 \
      csv-stringify@6 \
      dotenv@18 \
      zod@4 \
      axios-retry@4 \
      sentiment@5 \
      cheerio@1 \
      exceljs@4 \
      node-fetch@3 \
      express@4 && \
    node -e "const db = require('better-sqlite3')(':memory:'); db.prepare('SELECT 1').get(); db.close()"

# Create workspace directories
RUN mkdir -p /workspace/group /workspace/global /workspace/extra /workspace/ipc/messages /workspace/ipc/tasks /workspace/ipc/input

COPY --chmod=755 prepare-drugbank.sh entrypoint.sh /app/

# Set ownership to node user (non-root) for writable directories
RUN chown -R node:node /workspace && chmod 777 /home/node

# Switch to non-root user (required for --dangerously-skip-permissions)
USER node

# Set working directory to group workspace
WORKDIR /workspace/group

# Entry point reads JSON from stdin, outputs JSON to stdout
ENTRYPOINT ["/app/entrypoint.sh"]
