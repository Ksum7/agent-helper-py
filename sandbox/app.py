import subprocess
import sys

from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="Code Sandbox")

RUNNER_PATH = "/app/runner.py"
TIMEOUT_SECONDS = 5


class ExecuteRequest(BaseModel):
    code: str = Field(max_length=10000)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/execute")
async def execute(req: ExecuteRequest) -> dict:
    try:
        proc = subprocess.run(
            [sys.executable, RUNNER_PATH],
            input=req.code,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return {"error": f"Execution timed out after {TIMEOUT_SECONDS}s"}

    result = None
    output_lines = []
    for line in proc.stdout.splitlines():
        if line.startswith("__RESULT__"):
            result = line[len("__RESULT__"):]
        else:
            output_lines.append(line)

    error = None
    for line in proc.stderr.splitlines():
        if line.startswith("__ERROR__"):
            error = line[len("__ERROR__"):]
    if error is None and proc.returncode != 0 and proc.stderr:
        error = proc.stderr.strip()

    return {
        "output": "\n".join(output_lines),
        "result": result,
        "error": error,
    }
