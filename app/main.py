from dotenv import load_dotenv
load_dotenv()

from app.api.router import api_router
from fastapi.middleware.cors import  CORSMiddleware

origins=[
    "*"
]



from fastapi import FastAPI
import logging


# Configure global logging format
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger("EngPilot")
logger.info("Initializing EngPilot...")

app = FastAPI(title="EngPilot")

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)

