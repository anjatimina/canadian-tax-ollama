#!/bin/bash
set -e

echo ""
echo "========================================"
echo "  Canadian Tax Advisor — Ollama Edition"
echo "========================================"
echo ""

# Check Ollama
if ! command -v ollama &> /dev/null; then
  echo "ERROR: Ollama is not installed."
  echo "Install it with:  brew install ollama"
  echo "Then run:         ollama pull llama3"
  exit 1
fi

# Start Ollama in background if not already running
if ! curl -s http://localhost:11434/api/tags > /dev/null 2>&1; then
  echo "Starting Ollama server..."
  ollama serve &
  sleep 3
fi

# Check model
MODEL=${OLLAMA_MODEL:-llama3}
if ! ollama list | grep -q "^$MODEL"; then
  echo "Model '$MODEL' not found. Pulling it now (this may take a few minutes)..."
  ollama pull "$MODEL"
fi

# Set up Python env
if [ ! -d "venv" ]; then
  python3 -m venv venv
fi
source venv/bin/activate
pip install -q -r requirements.txt

echo ""
echo "  Model:  $MODEL"
echo "  URL:    http://localhost:8002"
echo ""

uvicorn server:app --host 0.0.0.0 --port 8002 --reload
