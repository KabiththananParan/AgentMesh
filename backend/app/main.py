from fastapi import FastAPI

app = FastAPI(
    title="AgentMesh API"
)

@app.get("/")
def read_root():
    return {"message": "Backend is running successfully!"}