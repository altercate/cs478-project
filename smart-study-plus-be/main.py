from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routes import ( 
    upload_routes, 
    study_guide_routes, 
    auth_routes, 
    user_profile_routes, 
    analytics_routes,
    study_session_routes,
    mastery_routes
)
import logging

app = FastAPI()

# Include routers
app.include_router(upload_routes.router, prefix="/api", tags=["Upload"])
app.include_router(study_guide_routes.router, prefix="/api/study-guides", tags=["Study Guides"])
app.include_router(auth_routes.router, prefix="/api/auth", tags=["Auth"])
app.include_router(user_profile_routes.router, prefix="/api/users", tags=["User Profiles"])
app.include_router(analytics_routes.router, prefix="/api/analytics", tags=["Analytics"])
app.include_router(study_session_routes.router, prefix="/api/study-sessions", tags=["Study Sessions"])
app.include_router(mastery_routes.router, prefix="/api", tags=["Mastery"])

@app.get("/api/health", tags=["Health"])
def health_check():
    return {"status": "healthy"} 