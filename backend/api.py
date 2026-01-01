from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from kg import get_inspired_by, get_collaborated_with

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/inspired_by/{artist_name}")
def get_inspired_by_endpoint(artist_name: str):
    return get_inspired_by(artist_name)


@app.get("/collaborated_with/{artist_name}")
def get_collaborated_with_endpoint(artist_name: str):
    return get_collaborated_with(artist_name)
