from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import uvicorn
from report_processor import process_medical_report, ReportInputError, ReportServiceError
from recommendation_engine import get_recommendation

app = FastAPI(title="NadirCare API", version="1.0.0")

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify exact origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
async def root():
    return {"message": "NadirCare API is running"}

@app.post("/upload")
async def upload_report(file: UploadFile = File(...)):
    """
    Upload a medical report (image or PDF) and get recommendations.
    """
    try:
        content_type = (file.content_type or "").lower()
        allowed_types = {"image/jpeg", "image/jpg", "image/png", "application/pdf"}
        if content_type not in allowed_types:
            raise HTTPException(status_code=400, detail="Please upload a JPG, PNG, or PDF CBC report.")
        if content_type == "image/jpg":
            content_type = "image/jpeg"

        contents = await file.read(10 * 1024 * 1024 + 1)
        if not contents:
            raise HTTPException(status_code=400, detail="The uploaded file is empty.")
        if len(contents) > 10 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Please upload a file smaller than 10 MB.")

        signatures = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n", "application/pdf": b"%PDF-"}
        if not contents.startswith(signatures[content_type]):
            raise HTTPException(status_code=400, detail="The file does not match its declared format. Please upload a JPG, PNG, or PDF.")

        parsed_data = await process_medical_report(contents, content_type, file.filename or "report")

        # Get recommendation based on parsed data
        recommendation = get_recommendation(parsed_data)
        
        return JSONResponse(content=recommendation)
    
    except HTTPException:
        raise
    except ReportInputError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except ReportServiceError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except ValueError as e:
        print(f"Setup error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        print(f"Error processing file: {str(e)}")
        raise HTTPException(status_code=500, detail="Could not process the report. Please try again.")

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)

