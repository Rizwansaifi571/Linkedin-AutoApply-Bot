'''
Author:     Mohd Rizwan
LinkedIn:   https://www.linkedin.com/in/rizwansaifi2614/

Copyright (c) 2026 Mohd Rizwan

License:    MIT License
            https://opensource.org/license/mit

GitHub:     https://github.com/Rizwansaifi571/Linkedin-AutoApply-Bot

------------------------------------------------------------------------------
Provider-agnostic AI layer built on LangChain + LangGraph.

A single code path serves OpenAI, any OpenAI-compatible endpoint (Ollama,
LM Studio, DeepSeek, vLLM, and similar) and Google Gemini. Pick the provider,
model, key and URL in `config/secrets.py`.

Public interface (used by runAiBot.py):
    create_ai_client()  -> AIClient | None
    extract_skills(client, job_description) -> dict
    answer_question(client, question, ...)  -> str
    close_ai_client(client) -> None
------------------------------------------------------------------------------
'''

from __future__ import annotations

import os
import re
import time
import hashlib
import threading
from typing import Optional

from pydantic import BaseModel, Field
from typing_extensions import TypedDict

from langchain.chat_models import init_chat_model
from langgraph.graph import StateGraph, START, END

import config.secrets as cfg
from config.settings import showAiErrorAlerts
from modules.helpers import print_lg, critical_error_log, logger, convert_to_json
from modules.ai.prompts import extract_skills_prompt, ai_answer_prompt

try:
    from pyautogui import confirm
except Exception:  # pyautogui may be unavailable in headless environments
    confirm = None


# Whether to keep popping up AI error dialogs (disabled once the user asks to pause them).
_alerts_enabled = bool(showAiErrorAlerts)
_answer_cache: dict[tuple, str] = {}
_ai_unavailable = False
_ai_limit_reached = False


def _is_transient_ai_error(error: Exception) -> bool:
    '''Return True for provider/network failures where retrying this run is not useful.'''
    text = str(error).upper()
    return any(marker in text for marker in (
        "429", "500", "502", "503", "504", "UNAVAILABLE",
        "RESOURCE_EXHAUSTED", "QUOTA", "TIMEOUT", "CONNECTERROR",
        "CONNECTION", "NAME OR SERVICE NOT KNOWN",
    ))


def _disable_ai_for_run(error: Exception) -> None:
    '''Stop subsequent AI calls after a provider outage so the bot can keep applying.'''
    global _ai_unavailable
    _ai_unavailable = True
    logger.warning("AI unavailable for the rest of this run. Using local answers and fallbacks. %s", error)


AI_CALL_TIMEOUT_SECONDS = 45
AI_MINUTE_LIMIT_WAIT_SECONDS = 60


def _with_deadline(call, *args, **kwargs):
    '''
    Run one AI request with a hard deadline. With no timeout a stalled provider request
    blocked the bot forever (the log stopped right after reading a job description). The
    stalled request is left in a daemon thread, so it can't block the bot from exiting
    either; the caller treats the TIMEOUT like any other outage.
    '''
    outcome = {}
    def run():
        try: outcome["value"] = call(*args, **kwargs)
        except BaseException as e: outcome["error"] = e
    worker = threading.Thread(target=run, daemon=True, name="ai-call")
    worker.start()
    worker.join(AI_CALL_TIMEOUT_SECONDS)
    if worker.is_alive():
        raise TimeoutError(f"TIMEOUT: the AI provider did not answer within {AI_CALL_TIMEOUT_SECONDS} seconds")
    if "error" in outcome: raise outcome["error"]
    return outcome.get("value")


def _is_quota_error(error: Exception) -> bool:
    return re.search(r"\b429\b|RESOURCE_EXHAUSTED|QUOTA", str(error).upper()) is not None


def _ask_model(call, *args, **kwargs):
    '''
    One AI request with a deadline. A limit per minute is waited out once. Any other used-up
    limit (per day, no credit) lasts, so it is remembered: `ai_limit_reached` ends the run.
    '''
    global _ai_limit_reached
    try:
        return _with_deadline(call, *args, **kwargs)
    except Exception as e:
        error = e
        if _is_quota_error(e) and re.search(r"per ?min", str(e).lower()) and not re.search(r"per ?day", str(e).lower()):
            print_lg(f"The AI allows only a few requests per minute. Waiting {AI_MINUTE_LIMIT_WAIT_SECONDS} seconds.")
            time.sleep(AI_MINUTE_LIMIT_WAIT_SECONDS)
            try: return _with_deadline(call, *args, **kwargs)
            except Exception as again: error = again
        if _is_quota_error(error) and not _ai_limit_reached:
            _ai_limit_reached = True
            print_lg("\n###############  Your AI limit is used up. The bot stops here, so no more jobs are skipped.  ###############\n"
                     "Run it again when the limit resets (usually the next day), pick another AI model, or add credit with your AI provider.\n")
        raise error


def ai_limit_reached() -> bool:
    '''True once the provider said that the AI limit is used up. Stays True for the whole run.'''
    return _ai_limit_reached


def reset_ai_availability() -> None:
    '''Give the AI another chance (called per search role): a 429 quota or outage is often
    over minutes later, and a non-stop run would otherwise never use AI again.'''
    global _ai_unavailable
    _ai_unavailable = False


def _ai_error_alert(message: str, error: Exception, title: str = "AI Error") -> None:
    '''Log an AI error and (optionally) show a dismissible dialog, mirroring the rest of the tool.'''
    global _alerts_enabled
    if _alerts_enabled and confirm is not None:
        try:
            choice = confirm(f"{message}\n\n{error}\n", title, ["Pause AI alerts", "Okay, continue"])
            if choice == "Pause AI alerts":
                _alerts_enabled = False
        except Exception:
            pass
    critical_error_log(message, error)


def _resolve_provider(name: Optional[str]) -> str:
    '''
    Map the user-facing provider name to a LangChain model provider.
    Everything OpenAI-compatible (OpenAI, Ollama, LM Studio, DeepSeek, vLLM, ...)
    runs through the "openai" provider by pointing the URL at the right server.
    '''
    n = (name or "openai").strip().lower()
    if n in ("gemini", "google", "google_genai", "google-genai"):
        return "google_genai"
    return "openai"


def _msg_text(message) -> str:
    '''Extract plain text from a LangChain message (handles str content and content-block lists).'''
    text = getattr(message, "text", None)
    if callable(text):
        try:
            text = text()
        except Exception:
            text = None
    if isinstance(text, str) and text:
        return text
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict):
                parts.append(block.get("text") or block.get("content") or "")
            else:
                parts.append(str(block))
        return "".join(parts)
    return str(content)


class AIClient:
    '''Small holder for the chat model and its compiled answer graph.'''
    def __init__(self, model):
        self.model = model
        self.answer_graph = _build_answer_graph(model)


def create_ai_client() -> Optional[AIClient]:
    '''
    Build the chat model from `config/secrets.py`.
    Returns an `AIClient`, or `None` if AI is turned off or setup fails.
    '''
    if not cfg.use_AI:
        print_lg("AI is turned off (use_AI = False in config/secrets.py). Skipping AI setup.")
        return None
    try:
        provider = _resolve_provider(cfg.ai_provider)
        model_name = cfg.llm_model
        api_key = (getattr(cfg, "llm_api_key", "") or "").strip()
        temperature = getattr(cfg, "llm_temperature", None)

        kwargs = {}
        # Some newer models only accept their default temperature; leave it unset unless the user opts in.
        if temperature is not None:
            kwargs["temperature"] = temperature

        if provider == "google_genai":
            if api_key and api_key.lower() != "not-needed":
                os.environ.setdefault("GOOGLE_API_KEY", api_key)
            # Do not let a provider outage block a job for several retry backoffs. A
            # failed request disables AI for this run and local fallbacks take over.
            kwargs["max_retries"] = 0
            model = init_chat_model(model_name, model_provider="google_genai", **kwargs)
        else:
            base_url = (getattr(cfg, "llm_api_url", "") or "").strip()
            # OpenAI-compatible servers accept any key; use a placeholder when none is given.
            kwargs["api_key"] = api_key or "not-needed"
            if base_url:
                kwargs["base_url"] = base_url
            model = init_chat_model(model_name, model_provider="openai", **kwargs)

        print_lg("---- AI CLIENT READY ----")
        print_lg(f"Provider: {cfg.ai_provider}   |   Model: {model_name}")
        print_lg("Change these anytime in ./config/secrets.py")
        print_lg("-------------------------")
        return AIClient(model)
    except Exception as e:
        _ai_error_alert(
            "Could not start the AI client. Check your provider, model name, API key and URL in config/secrets.py.",
            e,
        )
        return None


def close_ai_client(client: Optional[AIClient]) -> None:
    '''LangChain chat models hold no long-lived connection to close; kept for interface symmetry.'''
    return None


# --------------------------------------------------------------------------- #
# Skill extraction (structured output)
# --------------------------------------------------------------------------- #
class ExtractedSkills(BaseModel):
    '''Skills extracted from a job description and grouped into five buckets.'''
    tech_stack: list[str] = Field(default_factory=list, description="Programming languages, frameworks, libraries, databases and tools")
    technical_skills: list[str] = Field(default_factory=list, description="Technical expertise beyond specific tools (system design, data engineering, ...)")
    other_skills: list[str] = Field(default_factory=list, description="Non-technical / soft skills (communication, leadership, teamwork, ...)")
    required_skills: list[str] = Field(default_factory=list, description="Skills explicitly listed as required or expected")
    nice_to_have: list[str] = Field(default_factory=list, description="Skills listed as preferred or beneficial but not mandatory")


def extract_skills(client: Optional[AIClient], job_description: str, stream: bool = False) -> dict:
    '''
    Extract and classify skills from a job description.
    Returns a dict with the five skill buckets, or an ``{"error": ...}`` dict on failure.
    '''
    if not client or not job_description or _ai_unavailable:
        return {"error": "AI client unavailable or empty job description."}
    prompt = extract_skills_prompt.format(job_description)
    try:
        structured = client.model.with_structured_output(ExtractedSkills)
        result = _ask_model(structured.invoke, prompt)
        return result.model_dump()
    except Exception as e:
        if _is_transient_ai_error(e):
            _disable_ai_for_run(e)
            return {"error": str(e)}
        # Some local or older models don't support structured output — fall back to plain JSON parsing.
        logger.warning("Structured skill extraction unavailable, falling back to plain parsing. %s", e)
        try:
            return convert_to_json(_msg_text(_ask_model(client.model.invoke, prompt)))
        except Exception as e2:
            if _is_transient_ai_error(e2):
                _disable_ai_for_run(e2)
                return {"error": str(e2)}
            _ai_error_alert("Could not extract skills from the job description.", e2)
            return {"error": str(e2)}


# --------------------------------------------------------------------------- #
# Question answering (LangGraph pipeline)
# --------------------------------------------------------------------------- #
class _AnswerState(TypedDict, total=False):
    question: str
    options: Optional[list]
    question_type: str
    job_description: Optional[str]
    about_company: Optional[str]
    user_information: Optional[str]
    earlier_answers: Optional[dict]
    prompt: str
    raw: str
    answer: str


def _is_unknown(answer: str) -> bool:
    return answer.strip().strip("\"'.*`").upper().startswith("UNKNOWN")


def _build_answer_graph(model):
    '''
    Compile a small LangGraph pipeline for answering a form question:

        build_prompt -> generate -> (route by question type) -> format_text | select_option

    Free-text questions are returned as-is; select questions are snapped to one of
    the allowed options. The graph gives us a clean seam to extend later (validation,
    retries, resume/cover-letter nodes).
    '''
    def build_prompt(state: _AnswerState) -> dict:
        prompt = ai_answer_prompt.format(state.get("user_information") or "N/A", state.get("question") or "")
        jd = state.get("job_description")
        if jd and jd != "Unknown":
            prompt += f"\n\nJob description:\n{jd}"
        about = state.get("about_company")
        if about and about != "Unknown":
            prompt += f"\n\nAbout the company:\n{about}"
        earlier = state.get("earlier_answers")
        if earlier and not state.get("options"):
            prompt += "\n\nAlready answered on this form (rule 11):\n" + "\n".join(f"- {q}\n  {a}" for q, a in earlier.items())
        options = state.get("options")
        if options:
            prompt += "\n\nAnswer with exactly one of these options, or UNKNOWN:\n" + "\n".join(f"- {o}" for o in options)
        elif state.get("question_type") == "textarea":
            prompt += "\n\nThe form has a large text box here: write a full answer (rules 5 to 7 and 9 to 11), not just Yes or No."
        if state.get("question_type") in ("text", "textarea"):
            # Last in the prompt: small models follow what they read last.
            prompt += ("\n\nCheck before you reply: everything said about past work, including who it helped and what it was for, "
                       "must be in the applicant information, not only in the job description. Any other method starts with \"I would\".")
        return {"prompt": prompt}

    def generate(state: _AnswerState) -> dict:
        message = model.invoke(state["prompt"])
        return {"raw": _msg_text(message).strip()}

    def format_text(state: _AnswerState) -> dict:
        return {"answer": (state.get("raw") or "").strip()}

    def select_option(state: _AnswerState) -> dict:
        raw = (state.get("raw") or "").strip()
        if _is_unknown(raw):
            return {"answer": raw}
        options = state.get("options") or []
        for opt in options:                       # exact
            if raw == opt:
                return {"answer": opt}
        low = raw.lower()
        for opt in options:                       # case-insensitive
            if low == opt.lower():
                return {"answer": opt}
        # Whole words, and only when a single option fits: as plain substrings "No" was found
        # inside "Not sure" and "1" inside "10+ years".
        def holds(text, part): return bool(part) and re.search(r"(?<!\w)" + re.escape(part) + r"(?!\w)", text) is not None
        fitting = [opt for opt in options if holds(low, opt.strip().lower()) or holds(opt.lower(), low)]
        if len(fitting) == 1:
            return {"answer": fitting[0]}
        return {"answer": raw}

    def route(state: _AnswerState) -> str:
        return "select" if state.get("question_type") in ("single_select", "multiple_select") else "text"

    graph = StateGraph(_AnswerState)
    graph.add_node("build_prompt", build_prompt)
    graph.add_node("generate", generate)
    graph.add_node("format_text", format_text)
    graph.add_node("select_option", select_option)
    graph.add_edge(START, "build_prompt")
    graph.add_edge("build_prompt", "generate")
    graph.add_conditional_edges("generate", route, {"text": "format_text", "select": "select_option"})
    graph.add_edge("format_text", END)
    graph.add_edge("select_option", END)
    return graph.compile()


def answer_question(
    client: Optional[AIClient],
    question: str,
    options: Optional[list] = None,
    question_type: str = "text",
    job_description: Optional[str] = None,
    about_company: Optional[str] = None,
    user_information_all: Optional[str] = None,
    stream: bool = False,
    earlier_answers: Optional[dict] = None,
) -> str:
    '''
    Generate an answer to a single application-form question.
    Returns the answer string, or "" if AI is unavailable, the call fails or the AI does not
    know (the prompt makes it say UNKNOWN instead of guessing). `earlier_answers` holds the
    written answers already given on the same form, so the next one can use another example.
    '''
    global _ai_unavailable
    if not client or not question or _ai_unavailable:
        return ""
    cache_key = (
        id(client), question.strip().lower(), tuple(options or []), question_type,
        hashlib.sha256((job_description or "").encode("utf-8")).hexdigest()[:16],
    )
    if cache_key in _answer_cache:
        return _answer_cache[cache_key]
    try:
        final = _ask_model(client.answer_graph.invoke, {
            "question": question,
            "options": options,
            "question_type": question_type,
            "job_description": job_description,
            "about_company": about_company,
            "user_information": user_information_all,
            "earlier_answers": earlier_answers,
        })
        answer = final.get("answer", "") or ""
        if _is_unknown(answer): answer = ""
        _answer_cache[cache_key] = answer
        print_lg(f'AI answered "{question}" -> "{answer or "UNKNOWN"}"')
        return answer
    except Exception as e:
        if _is_transient_ai_error(e):
            _disable_ai_for_run(e)
        else:
            _ai_error_alert("Could not generate an AI answer for a question.", e)
        return ""
