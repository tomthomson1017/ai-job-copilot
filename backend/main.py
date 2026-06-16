from fastapi import FastAPI, UploadFile, File, HTTPException, Form
from fastapi.middleware.cors import CORSMiddleware
from database import SessionLocal, JobApplication
from datetime import datetime
import fitz
import re
import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
app = FastAPI()

# Allow React to talk to FastAPI
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

def clean_text(text: str) -> str:
    text = re.sub(r'[^\x00-\x7F]+', ' ', text)
    text = re.sub(r'\s+', ' ', text)
    text = text.strip()
    return text

def analyze_cv(cv_text: str) -> dict:
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {
                "role": "system",
                "content": "You are an expert CV analyzer and career coach."
            },
            {
                "role": "user",
                "content": f"""Analyze this CV and provide:
1. Top 5 technical skills
2. Years of experience
3. 3 strongest points
4. 3 areas for improvement

CV Text:
{cv_text}"""
            }
        ]
    )
    return {"analysis": response.choices[0].message.content}

def compare_cv_job(cv_text: str, job_description: str) -> dict:
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {
                "role": "system",
                "content": "You are an expert recruitment consultant and CV analyzer."
            },
            {
                "role": "user",
                "content": f"""Compare this CV against the job description and provide:
1. Match score out of 100
2. Matching skills found in both
3. Missing skills from CV
4. 3 specific recommendations
5. Overall summary

CV:
{cv_text}

Job Description:
{job_description}"""
            }
        ]
    )
    return {"comparison": response.choices[0].message.content}

def save_to_database(filename: str, job_description: str,
                     match_score: int, analysis: str):
    db = SessionLocal()
    try:
        application = JobApplication(
            filename=filename,
            job_description=job_description,
            match_score=match_score,
            analysis=analysis,
            created_at=datetime.now()
        )
        db.add(application)
        db.commit()
        return {"status": "saved successfully"}
    except Exception as e:
        db.rollback()
        print(f"DATABASE ERROR: {e}")
        return {"error": str(e)}
    finally:
        db.close()

@app.get("/")
def read_root():
    return {"message": "AI Job Copilot API is running!"}

@app.post("/upload-cv")
async def upload_cv(file: UploadFile = File(...)):
    if file.content_type != "application/pdf":
        raise HTTPException(
            status_code=400,
            detail="Only PDF files are allowed!"
        )
    content = await file.read()
    pdf_document = fitz.open(stream=content, filetype="pdf")
    text = ""
    for page in pdf_document:
        text += page.get_text()
    cleaned_text = clean_text(text)
    analysis = analyze_cv(cleaned_text)
    return {
        "filename": file.filename,
        "pages": len(pdf_document),
        "text_preview": cleaned_text[:500],
        "analysis": analysis
    }

@app.post("/job-match")
async def job_match(
    file: UploadFile = File(...),
    job_description: str = Form(...)
):
    if file.content_type != "application/pdf":
        raise HTTPException(
            status_code=400,
            detail="Only PDF files are allowed!"
        )
    content = await file.read()
    pdf_document = fitz.open(stream=content, filetype="pdf")
    text = ""
    for page in pdf_document:
        text += page.get_text()
    cleaned_text = clean_text(text)
    comparison = compare_cv_job(cleaned_text, job_description)
    result = save_to_database(
        filename=file.filename,
        job_description=job_description,
        match_score=0,
        analysis=str(comparison)
    )
    return {
        "filename": file.filename,
        "job_match": comparison,
        "saved": result
    }

@app.get("/applications")
def get_applications():
    db = SessionLocal()
    try:
        applications = db.query(JobApplication).all()
        return {"applications": [
            {
                "id": app.id,
                "filename": app.filename,
                "match_score": app.match_score,
                "created_at": str(app.created_at)
            }
            for app in applications
        ]}
    except Exception as e:
        return {"error": str(e)}
    finally:
        db.close()