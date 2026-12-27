# NadirCare Backend API

FastAPI backend for medical report analysis using OCR and AI.

## 🚀 Quick Start

### Local Development

```bash
# Install dependencies
pip install -r requirements.txt

# No system dependencies required

# Run the server
python main.py
```

Server runs at: `http://localhost:8080`

### OpenRouter with local OCR

Install Tesseract on the development machine. On macOS, run `brew install
tesseract`. Install the Python dependencies and start the backend.

```bash
pip install -r requirements.txt
python main.py
```

Set these values in `backend/.env`.

```dotenv
OPENROUTER_API_KEY=your_key
OPENROUTER_MODEL=openrouter/free
```

The backend extracts text locally using Tesseract for images and scanned PDFs.
It reads embedded PDF text directly when available. Only extracted text is sent
to OpenRouter for CBC classification. ANC is checked against the local text
and converted to cells per microliter. Unclear or conflicting values are
rejected.

Text input can reduce model input costs compared with image input. OCR can
misread small text and units. Extracted text may still contain patient
identifiers, so review the data handling requirements before using real reports.

### 🌐 Cloud Deployment

See **[DEPLOYMENT.md](DEPLOYMENT.md)** for complete deployment guide to Render (free tier).

### Quick Deploy to Render

1. Push code to GitHub
2. Create new Web Service on Render
3. Connect GitHub repository
4. Set root directory to `backend`
5. Deploy!

Render will automatically:
- Install Python dependencies
- Start your API

## 📡 API Endpoints

### `GET /`
Health check endpoint.

**Response:**
```json
{
  "message": "NadirCare API is running"
}
```

### `POST /upload`
Upload a medical report (image or PDF) for analysis.

**Request:**
- Method: `POST`
- Content-Type: `multipart/form-data`
- Body: `file` (JPG, PNG, or PDF)

**Response:**
```json
{
  "recommendation": "ADMISSION" | "DOCTOR_VISIT" | "HOME_MEDICATION",
  "severity": "low" | "moderate" | "high" | "critical",
  "reasoning": "Explanation of recommendation",
  "conditions": ["List of conditions"],
  "symptoms": ["List of symptoms"],
  "next_steps": ["Recommended actions"]
}
```

**Example:**
```bash
curl -X POST http://localhost:8000/upload \
  -F "file=@medical_report.pdf"
```

## 🛠️ Tech Stack

- **FastAPI** - Modern Python web framework
- **Uvicorn** - ASGI server
- **Pillow** - Image processing
- **OpenRouter** - Medical report analysis

## 📂 Project Structure

```
backend/
├── main.py                    # FastAPI app & endpoints
├── report_processor.py        # OCR & text extraction
├── recommendation_engine.py   # Medical recommendations
├── requirements.txt           # Python dependencies
├── render.yaml               # Render deployment config
├── build.sh                  # Build script for Render
├── DEPLOYMENT.md             # Deployment guide
└── README.md                 # This file
```

## 🔧 Development

### Running Tests

```bash
python test_backend.py
```

### Adding Dependencies

```bash
pip install package_name
pip freeze > requirements.txt
```

### Local Testing with Android Emulator

The Android emulator uses `10.0.2.2` to access `localhost`:
- Your app should point to: `http://10.0.2.2:8000`

### Local Testing with Physical Device

Use your computer's IP address:
```bash
# Find your IP (macOS)
ipconfig getifaddr en0

# Update Android app to use: http://YOUR_IP:8000
```

## 🔒 Security

- Set `OPENROUTER_API_KEY` in environment variables (never commit to git)
- Update CORS settings in `main.py` for production
- Use HTTPS in production (Render provides free SSL)

## 📝 Notes

- Report analysis requires OPENROUTER_API_KEY.
- First request after cold start may be slow (free tier limitation)

## 🆘 Troubleshooting

**Port 8000 already in use:**
```bash
lsof -ti:8000 | xargs kill -9
```

## 📚 Resources

- [FastAPI Documentation](https://fastapi.tiangolo.com)
- [Render Documentation](https://render.com/docs)
- [OpenRouter Documentation](https://openrouter.ai/docs)

---

Built with ❤️ for NadirCare
