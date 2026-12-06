from fastapi import FastAPI

from .connectors import fixture

app = FastAPI(title="DeployBridge shipment fixtures")


@app.get("/shipments")
def shipments():
    return fixture("logistics", "shipments.json")
