"""
gemini_manager.py
=================
Manages a pool of Gemini API keys with rotation on rate-limit errors.

Usage:
    from gemini_manager import key_manager
    client = key_manager.get_client()            # sync
    client = key_manager.get_client()            # same call for async (client.aio.*)
    key_manager.rotate_key()                     # call when 429 hit
    key_manager.reset_keys()                     # call after waiting
"""

import os
from dotenv import load_dotenv
from google import genai

load_dotenv()


class GeminiKeyManager:
    def __init__(self):
        # Support comma-separated keys or a single key
        keys_str = os.getenv("GEMINI_API_KEY", "")
        self.keys = [k.strip() for k in keys_str.split(",") if k.strip()]
        if not self.keys:
            print("[WARN] No GEMINI_API_KEY found in environment.")
        self.current_index = 0
        print(f"[OK] Gemini key manager ready — {len(self.keys)} key(s) loaded.")

    def get_client(self) -> genai.Client:
        """Return a fresh Client for the currently active API key."""
        if not self.keys:
            raise RuntimeError("No Gemini API keys configured.")
        return genai.Client(api_key=self.keys[self.current_index])

    def current_key_label(self) -> str:
        return f"key {self.current_index + 1}/{len(self.keys)}"

    def rotate_key(self) -> bool:
        """Rotate to the next key. Returns True if a new key was selected, False if all exhausted."""
        if len(self.keys) <= 1:
            return False

        next_index = (self.current_index + 1) % len(self.keys)
        if next_index == 0:
            # Looped back to start — all keys have been tried
            return False

        self.current_index = next_index
        print(f"[OK] Rotated to Gemini {self.current_key_label()}")
        return True

    def reset_keys(self):
        """Reset to the first key after a wait cycle."""
        self.current_index = 0
        print(f"[OK] Reset to Gemini {self.current_key_label()}")


# Singleton instance
key_manager = GeminiKeyManager()
