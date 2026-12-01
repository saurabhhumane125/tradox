# backend/app/api/routes/auth_routes.py

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, RedirectResponse

from app.core.logger import setup_logger
from app.data_engine.broker.upstox_auth import upstox_auth

logger = setup_logger(__name__)
router = APIRouter()


@router.get("/upstox/login")
async def upstox_login():
    """Generate Upstox login URL and redirect user."""
    login_url = upstox_auth.get_login_url()
    logger.info("Redirecting to Upstox login")
    return RedirectResponse(url=login_url)


@router.get("/upstox/callback")
async def upstox_callback(code: str = "", error: str = ""):
    """Handle Upstox OAuth callback with authorization code."""
    if error:
        logger.error(f"Auth error from Upstox: {error}")
        return HTMLResponse(
            content=f"""
            <html>
            <body style='font-family:sans-serif;padding:40px'>
            <h2>❌ Authentication Failed</h2>
            <p>Error: {error}</p>
            </body>
            </html>
            """,
            status_code=400,
        )

    if not code:
        return HTMLResponse(
            content="""
            <html>
            <body style='font-family:sans-serif;padding:40px'>
            <h2>❌ No Authorization Code</h2>
            <p>Please try logging in again.</p>
            </body>
            </html>
            """,
            status_code=400,
        )

    success = await upstox_auth.exchange_code_for_token(code)

    if success:
        # Trigger universe load and data download after auth
        from app.data_engine.pipeline.universe_loader import universe_loader

        await universe_loader.load_instruments()

        return HTMLResponse(
            content="""
            <html>
            <body style='font-family:sans-serif;padding:40px;
                         background:#0a0a0a;color:#00ff88'>
            <h2>✅ Tradox Authentication Successful</h2>
            <p>You are now connected to Upstox.</p>
            <p>Data download has started in background.</p>
            <p>You can close this window.</p>
            <p><a href='http://localhost:3000' 
                  style='color:#00ff88'>
                  Go to Tradox Dashboard →
               </a>
            </p>
            </body>
            </html>
            """
        )
    else:
        return HTMLResponse(
            content="""
            <html>
            <body style='font-family:sans-serif;padding:40px'>
            <h2>❌ Token Exchange Failed</h2>
            <p>Check your API credentials in .env file.</p>
            </body>
            </html>
            """,
            status_code=500,
        )


@router.get("/status")
async def auth_status():
    return {
        "authenticated": upstox_auth.is_token_valid(),
        "token_valid": upstox_auth.is_token_valid(),
    }
