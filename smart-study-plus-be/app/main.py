from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.database.init_db import init_indexes
from app.database.connection import db
from app.routes import user_routes, rag_routes, study_guide_routes, mastery_routes, logging_routes
import os
from dotenv import load_dotenv
# from app.routes.user_routes import router as user_router

ENV = os.getenv("ENV", "development")
dotenv_path = ".env.prod" if ENV == "production" else ".env.dev"
load_dotenv(dotenv_path)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001", "https://ssp.catfile.me", "https://ssplus.vercel.app", "https://ssp-ruby.vercel.app", "https://ssp-quang08s-projects.vercel.app/"], 
    allow_credentials=True,
    allow_methods=["*"],  # Allows all methods
    allow_headers=["*"],  # Allows all headers
)

# Log middleware configuration
print(f"CORS middleware configured with origins: {app.user_middleware[0].kwargs['allow_origins']}")
print(f"CORS middleware configured with methods: {app.user_middleware[0].kwargs['allow_methods']}")
print(f"CORS middleware configured with headers: {app.user_middleware[0].kwargs['allow_headers']}")

# Add debugging middleware
@app.middleware("http")
async def log_requests(request, call_next):
    path = request.url.path
    method = request.method
    if path.startswith("/api/user/create") or "create" in path:
        print(f"REQUEST: {method} {path}")
        try:
            body = await request.body()
            if body:
                print(f"Request body: {body.decode('utf-8')}")
        except Exception:
            pass
    
    response = await call_next(request)
    return response

# Auth is now handled on the client side

# Include the routers
print("Including routers...")
print(f"Including user_router at /api/user")
app.include_router(user_routes.router, prefix="/api/user", tags=["user"], include_in_schema=True)
print(f"Including rag_routes.router at /api/rag")
app.include_router(rag_routes.router, prefix="/api/rag", tags=["RAG - AI Tutor"])
print(f"Including study_guide_routes.router at /api/study-guide")
app.include_router(study_guide_routes.router, prefix="/api/study-guide", tags=["Study Guide"])
# Include mastery router
print(f"Including mastery_routes.router at /api") 
app.include_router(mastery_routes.router, prefix="/api", tags=["Mastery"])
# Include logging router
print(f"Including logging_routes.router at /api/logs")
app.include_router(logging_routes.router, prefix="/api/logs", tags=["Logging & Analytics"])
# app.include_router(bkt_routes.router, prefix="/api", tags=["Bayesian Knowledge Tracing"])

@app.on_event("startup")
async def startup_event():
    print("FastAPI app starting up...")
    init_indexes()
    print("Database indexes initialized")

@app.get("/")
def read_root():
    return {"message": "Welcome to FRM App!"}

@app.get("/users")
def get_users():
    users = list(db.users.find({}, {"_id": 0}))
    return {"users": users}
