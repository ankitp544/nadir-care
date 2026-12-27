#!/bin/bash

# Script to start the NadirCare backend server

echo "🚀 Starting NadirCare Backend Server..."
echo ""

# Navigate to backend directory
cd "$(dirname "$0")/backend"

# Check if virtual environment exists
if [ ! -d "venv" ]; then
    echo "📦 Creating virtual environment..."
    python3 -m venv venv
fi

# Activate virtual environment
echo "🔧 Activating virtual environment..."
source venv/bin/activate

# Check if requirements are installed
if ! python -c "import fastapi, httpx, PIL, pymupdf, dotenv" 2>/dev/null; then
    echo "📥 Installing dependencies..."
    pip install -r requirements.txt
fi

# OpenRouter analysis uses local Tesseract OCR.
if ! command -v tesseract >/dev/null 2>&1; then
    echo "Local OCR requires Tesseract. Install it with: brew install tesseract"
fi

if ! python -c 'from dotenv import load_dotenv; import os; load_dotenv(".env"); raise SystemExit(0 if os.getenv("OPENROUTER_API_KEY") else 1)' 2>/dev/null; then
    echo "Set OPENROUTER_API_KEY in backend/.env before analyzing reports."
fi

# Start server
echo "✅ Starting server on http://0.0.0.0:8080"
echo "   Access from emulator at: http://10.0.2.2:8080"
echo "   Press CTRL+C to stop"
echo ""
python main.py

