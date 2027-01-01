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
It reads embedded PDF text directly when available. OpenRouter receives only
recognized CBC marker names and parsed ANC, WBC and neutrophil percentage
fields where available. By default, the original OCR text and report image are not sent.
ANC is checked against the local text and converted to cells per microliter.
Unclear or conflicting values are rejected.

Text input can reduce model input costs compared with image input. OCR can
misread small text and units. The transmitted fields still contain health data,
so review the data handling requirements before using real reports.

### Optional vision OCR fallback

To try vision transcription when local extraction lacks enough CBC markers or
usable ANC inputs, set the following in `backend/.env` and restart the backend.
Choose an OpenRouter model that accepts image input, for example
`google/gemini-3-flash-preview` if available on your account.

```dotenv
OCR_VISION_FALLBACK=true
OPENROUTER_VISION_MODEL=google/gemini-3-flash-preview
```

The fallback sends rendered report pages to OpenRouter and its selected
provider. Images can contain patient names and other sensitive information even
though the transcription prompt asks the model to omit identifiers. Enable this
only after reviewing consent, provider retention and applicable health-data
requirements. Use synthetic or appropriately de-identified reports for testing.
The backend limits PDFs to 10 pages and resizes vision images to at most 2200
pixels per side. Vision output passes through the same field parsing checks,
which cannot independently establish that the model read the image correctly.
Vision-derived ANC receives provisional guidance based on common adult ANC
thresholds. The UI includes a verification notice. ANC alone cannot determine
treatment or admission. Disable the fallback by removing the flag or setting it to
`false`. A readable but incorrect Tesseract result may not trigger fallback.

For multi-page PDFs, the backend searches embedded text for CBC markers and
uses local Tesseract previews for scanned pages. For PDFs over 10 pages with
no embedded matches, it also previews the remaining pages.
Only matching pages are passed to report extraction and vision fallback.
The search accepts up to 100 pages and has a 90-second OCR time budget.
If no CBC page can be identified, upload the relevant pages separately.
Vision page discovery across the full PDF is not enabled.

For temporary investigation, set `OCR_VISION_DEBUG_TEXT=true` and restart the
backend to log the vision model's raw transcription. This may include patient
identifiers and health data. Use only with synthetic or de-identified reports,
restrict access to logs, and disable the flag after debugging. The raw text is
never logged by this option when the flag is off.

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
