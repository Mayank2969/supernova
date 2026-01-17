"""CDP-based text capture for Antigravity IDE.

Captures visible text content from Antigravity by connecting to its 
Chrome DevTools Protocol port and extracting page content.

This bypasses network-level encryption by reading already-decrypted
content that is visible on screen.
"""

import asyncio
import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Optional, Protocol
from dataclasses import dataclass, asdict

logger = logging.getLogger(__name__)


@dataclass
class CapturedContent:
    """Represents a captured text snapshot."""
    captured_at: str
    content_hash: str
    text_content: str
    source: str = "antigravity"
    
    def to_dict(self) -> dict:
        return asdict(self)


class StorageBackend(Protocol):
    """Protocol for storage backends."""
    def store(self, data: dict) -> None:
        ...


class CDPCapture:
    """Captures text from Antigravity via Chrome DevTools Protocol.
    
    Uses MutationObserver + polling to detect text changes and
    capture new content as it appears.
    """
    
    def __init__(
        self,
        port: int = 9222,
        poll_interval: float = 2.0,
        backend: Optional[StorageBackend] = None,
    ):
        self.port = port
        self.poll_interval = poll_interval
        self.backend = backend
        self._last_content_hash: Optional[str] = None
        self._ws = None
        self._message_id = 0
        
    async def run(self) -> None:
        """Main capture loop."""
        import websockets
        import aiohttp
        
        # Get WebSocket URL from CDP
        ws_url = await self._get_websocket_url()
        if not ws_url:
            logger.error("Could not get WebSocket URL from CDP")
            return
        
        logger.info(f"Connecting to CDP WebSocket: {ws_url}")
        
        async with websockets.connect(ws_url) as ws:
            self._ws = ws
            logger.info("Connected to Antigravity CDP")
            
            # Enable Runtime domain
            await self._send_command("Runtime.enable")
            
            # Start polling loop
            while True:
                try:
                    await self._capture_text()
                    await asyncio.sleep(self.poll_interval)
                except Exception as e:
                    logger.error(f"Error during capture: {e}")
                    await asyncio.sleep(self.poll_interval)
    
    async def _get_websocket_url(self) -> Optional[str]:
        """Get WebSocket debugger URL from CDP HTTP endpoint."""
        import aiohttp
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(f"http://localhost:{self.port}/json") as resp:
                    if resp.status != 200:
                        logger.error(f"CDP HTTP returned {resp.status}")
                        return None
                    
                    pages = await resp.json()
                    
                    # Find the main page (not devtools or extension pages)
                    for page in pages:
                        if page.get("type") == "page":
                            ws_url = page.get("webSocketDebuggerUrl")
                            if ws_url:
                                return ws_url
                    
                    # Fallback to first item
                    if pages:
                        return pages[0].get("webSocketDebuggerUrl")
                    
                    return None
                    
        except aiohttp.ClientError as e:
            logger.error(f"Failed to connect to CDP: {e}")
            logger.error(f"Make sure Antigravity is running with --remote-debugging-port={self.port}")
            return None
    
    async def _send_command(self, method: str, params: Optional[dict] = None) -> dict:
        """Send a CDP command and wait for response."""
        self._message_id += 1
        message = {
            "id": self._message_id,
            "method": method,
            "params": params or {},
        }
        
        await self._ws.send(json.dumps(message))
        
        # Wait for matching response
        while True:
            response = await self._ws.recv()
            data = json.loads(response)
            if data.get("id") == self._message_id:
                return data
    
    async def _capture_text(self) -> None:
        """Capture all visible text from the page."""
        # Execute JavaScript to get all visible text
        js_code = """
        (() => {
            // Get all visible text content
            const allText = document.body.innerText;
            return allText;
        })()
        """
        
        result = await self._send_command(
            "Runtime.evaluate",
            {
                "expression": js_code,
                "returnByValue": True,
            }
        )
        
        if "error" in result:
            logger.error(f"CDP error: {result['error']}")
            return
        
        text_content = result.get("result", {}).get("result", {}).get("value", "")
        
        if not text_content:
            return
        
        # Hash to detect changes
        content_hash = hashlib.sha256(text_content.encode()).hexdigest()[:16]
        
        if content_hash == self._last_content_hash:
            # No change
            return
        
        self._last_content_hash = content_hash
        
        # Create capture record
        captured = CapturedContent(
            captured_at=datetime.now(timezone.utc).isoformat(),
            content_hash=content_hash,
            text_content=text_content,
        )
        
        logger.info(f"Captured new content (hash: {content_hash})")
        
        # Store it
        if self.backend:
            try:
                self.backend.store(captured.to_dict())
                logger.info("Content stored to backend")
            except Exception as e:
                logger.error(f"Failed to store content: {e}")
        else:
            # Print to console if no backend
            print(f"\n--- Captured at {captured.captured_at} ---")
            print(text_content[:500] + "..." if len(text_content) > 500 else text_content)
            print("---")
