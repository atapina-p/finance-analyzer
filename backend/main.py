from fastapi import FastAPI

app = FastAPI(title="Finance Analyzer API")


@app.get("/")
def home():
    return {"message": "Finance Analyzer API is running"}


@app.get("/health")
def health():
    return {"status": "ok"}