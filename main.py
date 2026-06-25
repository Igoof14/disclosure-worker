from fastapi import FastAPI

app = FastAPI()


@app.post("/pars-payment")
async def tasks(payload: dict):
    print(payload)

    return {"ok": True}