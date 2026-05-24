"""Curated list of models. Filters to providers whose API key is configured."""
import os

from fastapi import APIRouter

router = APIRouter(tags=["models"])

# Each entry: id (litellm format), label, provider, supports_reasoning, env_var
ALL_MODELS = [
    {"id": "groq/llama-3.3-70b-versatile", "label": "Llama 3.3 70B (Groq)", "provider": "groq",
     "reasoning": False, "env": "GROQ_API_KEY"},
    {"id": "groq/llama-3.1-8b-instant", "label": "Llama 3.1 8B (Groq)", "provider": "groq",
     "reasoning": False, "env": "GROQ_API_KEY"},
    {"id": "groq/meta-llama/llama-4-scout-17b-16e-instruct", "label": "Llama 4 Scout 17B (Groq)",
     "provider": "groq", "reasoning": False, "env": "GROQ_API_KEY"},
    {"id": "groq/openai/gpt-oss-20b", "label": "GPT-OSS 20B (Groq)",
     "provider": "groq", "reasoning": True, "env": "GROQ_API_KEY"},
    {"id": "groq/openai/gpt-oss-120b", "label": "GPT-OSS 120B (Groq)",
     "provider": "groq", "reasoning": True, "env": "GROQ_API_KEY"},
    {"id": "groq/qwen/qwen3-32b", "label": "Qwen3 32B (Groq)",
     "provider": "groq", "reasoning": True, "env": "GROQ_API_KEY"},

    {"id": "gemini/gemini-2.0-flash", "label": "Gemini 2.0 Flash", "provider": "gemini",
     "reasoning": False, "env": "GEMINI_API_KEY"},
    {"id": "gemini/gemini-1.5-flash", "label": "Gemini 1.5 Flash", "provider": "gemini",
     "reasoning": False, "env": "GEMINI_API_KEY"},
    {"id": "gemini/gemini-1.5-pro", "label": "Gemini 1.5 Pro", "provider": "gemini",
     "reasoning": False, "env": "GEMINI_API_KEY"},

    {"id": "openrouter/openai/gpt-4o-mini", "label": "GPT-4o Mini (OpenRouter)",
     "provider": "openrouter", "reasoning": False, "env": "OPENROUTER_API_KEY"},
    {"id": "openrouter/anthropic/claude-3.5-sonnet", "label": "Claude 3.5 Sonnet (OpenRouter)",
     "provider": "openrouter", "reasoning": False, "env": "OPENROUTER_API_KEY"},
    {"id": "openrouter/deepseek/deepseek-r1", "label": "DeepSeek R1 (OpenRouter)",
     "provider": "openrouter", "reasoning": True, "env": "OPENROUTER_API_KEY"},

    {"id": "openai/gpt-4o-mini", "label": "GPT-4o Mini (OpenAI)", "provider": "openai",
     "reasoning": False, "env": "OPENAI_API_KEY"},
    {"id": "openai/o3-mini", "label": "o3-mini (OpenAI)", "provider": "openai",
     "reasoning": True, "env": "OPENAI_API_KEY"},

    {"id": "anthropic/claude-3-5-haiku-latest", "label": "Claude 3.5 Haiku", "provider": "anthropic",
     "reasoning": False, "env": "ANTHROPIC_API_KEY"},
    {"id": "anthropic/claude-3-5-sonnet-latest", "label": "Claude 3.5 Sonnet", "provider": "anthropic",
     "reasoning": False, "env": "ANTHROPIC_API_KEY"},
]


@router.get("/models")
async def list_models():
    available = [
        {k: v for k, v in m.items() if k != "env"}
        for m in ALL_MODELS
        if os.getenv(m["env"])
    ]
    return {
        "items": available,
        "default": os.getenv("DEFAULT_MODEL"),
    }
