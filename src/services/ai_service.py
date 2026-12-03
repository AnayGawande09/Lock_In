"""
Gemini Backend Service & Asynchronous QThread Worker for LockIn AI Assistant.
Reads GEMINI_API_KEY / GEMINI_MODEL from environment variables (.env file).
"""

import os
from PySide6.QtCore import QThread, Signal
import dotenv

from src.utils.helpers import get_app_base_dir

# Load environment variables from .env file if present
ENV_PATH = get_app_base_dir() / ".env"
if ENV_PATH.exists():
    dotenv.load_dotenv(dotenv_path=ENV_PATH)
else:
    dotenv.load_dotenv()

DEFAULT_MODEL = "gemini-3.8-flash"

SYSTEM_PROMPT = (
    "You are LockIn AI, an intelligent, helpful study companion embedded in the LockIn desktop focus suite. "
    "Help the user study, summarize notes, solve problems, and remain focused. "
    "Keep responses clear, concise, structured, and friendly."
)


class GeminiService:
    """
    Gemini API service wrapper using the official google-genai SDK.
    Never hardcodes or logs API keys.
    """
    @staticmethod
    def get_api_key() -> str:
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not key or key == "your_gemini_api_key_here":
            return ""
        return key

    @staticmethod
    def get_model() -> str:
        return os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_MODEL

    @classmethod
    def generate_response(cls, prompt: str, doc_context: str = "", task_context: str = ""):
        """
        Generates streaming responses using the google-genai SDK.
        Returns a generator yielding response text chunks.
        """
        api_key = cls.get_api_key()
        if not api_key:
            raise ValueError(
                "⚠️ Gemini API key missing.\n"
                "Please add your GEMINI_API_KEY to the .env file in the project folder."
            )

        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)

        user_content = prompt
        if doc_context:
            snippet = doc_context[:1000].strip()
            user_content += f"\n\n[Active Document Excerpt]:\n{snippet}"

        if task_context:
            user_content += f"\n\n[Active Focus Goals]:\n{task_context}"

        response_stream = client.models.generate_content_stream(
            model=cls.get_model(),
            contents=user_content,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
            ),
        )

        for chunk in response_stream:
            if getattr(chunk, "text", None):
                yield chunk.text


class GeminiWorker(QThread):
    """
    Asynchronous QThread worker for executing Gemini API calls without freezing PySide6 UI.
    """
    chunk_received = Signal(str)      # Emits individual streaming text chunk
    response_finished = Signal(str)   # Emits complete response text when done
    error_occurred = Signal(str)      # Emits formatted error message if request fails

    def __init__(self, prompt: str, doc_context: str = "", task_context: str = ""):
        super().__init__()
        self.prompt = prompt
        self.doc_context = doc_context
        self.task_context = task_context

    def run(self):
        try:
            # Check API key before generator execution
            api_key = GeminiService.get_api_key()
            if not api_key:
                self.error_occurred.emit(
                    "⚠️ Gemini API key missing.\n"
                    "Please add your GEMINI_API_KEY to the .env file in the project folder."
                )
                return

            full_response = ""
            for chunk in GeminiService.generate_response(
                self.prompt, self.doc_context, self.task_context
            ):
                full_response += chunk
                self.chunk_received.emit(chunk)

            self.response_finished.emit(full_response)

        except ValueError as ve:
            self.error_occurred.emit(str(ve))

        except Exception as e:
            error_type = type(e).__name__
            err_msg = str(e)

            if "PermissionDenied" in error_type or "401" in err_msg or "403" in err_msg or "API_KEY_INVALID" in err_msg:
                user_msg = "⚠️ Authentication Error: Invalid Gemini API key. Check your GEMINI_API_KEY in .env."
            elif "DeadlineExceeded" in error_type or "Timeout" in err_msg:
                user_msg = "⚠️ Timeout Error: Gemini API request timed out. Please try again."
            elif "ResourceExhausted" in error_type or "429" in err_msg or "RESOURCE_EXHAUSTED" in err_msg:
                user_msg = "⚠️ Rate Limit Error: Gemini quota or rate limit exceeded."
            elif "Connection" in err_msg or "APIConnectionError" in error_type:
                user_msg = "⚠️ Network Error: Could not connect to Gemini. Check your internet connection."
            else:
                user_msg = f"⚠️ Gemini API Error: {err_msg}"

            self.error_occurred.emit(user_msg)
