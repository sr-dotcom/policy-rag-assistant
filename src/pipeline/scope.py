"""Scope classification: greeting/OOS/allowed gate applied before retrieval."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import anthropic

from src.clients import get_anthropic_client
from src.constants import (
    GENERATION_MODEL,
    HISTORY_SCOPE_CHECK,
    MAX_QUESTION_CHARS,
    SCOPE_CHECK_MAX_TOKENS,
    SCOPE_CONTENT_TRUNCATION,
)
from src.logging_utils import log_api_usage

logger = logging.getLogger(__name__)

_SCOPE_MODEL = GENERATION_MODEL

# ---------------------------------------------------------------------------
# Greeting / help intent — deterministic, no retrieval
# ---------------------------------------------------------------------------
_GREETING_RE = re.compile(
    r"^(?:hi|hello|hey|howdy|greetings|good\s+(?:morning|afternoon|evening))"
    r"(?:\s+there)?[!.\s]*$",
    re.IGNORECASE,
)
_HELP_RE = re.compile(
    r"^(?:help|help\s+me|what\s+can\s+you\s+do|how\s+can\s+you\s+help(?:\s+me)?"
    r"|what\s+do\s+you\s+do|how\s+do\s+you\s+work"
    r"|what\s+can\s+i\s+ask(?:\s+you)?|what\s+are\s+you|who\s+are\s+you)[?!.\s]*$",
    re.IGNORECASE,
)

GREETING_RESPONSE = (
    "I’m the UNC Charlotte Academic Policy Assistant. "
    "I can answer questions about official university academic policies, including:\n\n"
    "- **Grading** and **GPA** calculation\n"
    "- **Withdrawal** policies\n"
    "- **Academic standing** (probation and suspension)\n"
    "- **Graduation** requirements\n"
    "- **Course registration** (add/drop, auditing, enrollment)\n"
    "- **Transfer credit** (accepting credits from other schools)\n"
    "- **Academic calendar** (semesters, deadlines, Reading Day)\n"
    "- **Declaring a major** (when and how to choose your program)\n\n"
    "Here are some questions you can try:\n"
    '- "What is the add/drop deadline?"\n'
    '- "How is GPA calculated for undergraduate students?"\n'
    '- "How many transfer credits can I bring from a community college?"\n'
    '- "What does academic probation mean?"\n'
    '- "When must I declare a major?"'
)

REDIRECT_CATALOG: dict[str, dict[str, str]] = {
    "isso": {
        "office": "International Student & Scholar Office (ISSO)",
        "url": "https://isso.charlotte.edu/",
    },
    "financial_aid": {
        "office": "Office of Financial Aid",
        "url": "https://financialaid.charlotte.edu/",
    },
    "student_accounts": {
        "office": "Student Accounts / Bursar's Office",
        "url": "https://studentaccounts.charlotte.edu/",
    },
    "housing": {
        "office": "Housing and Residence Life",
        "url": "https://housing.charlotte.edu/",
    },
}


def _oos_refusal(catalog_key: str, topic_desc: str) -> str:
    entry = REDIRECT_CATALOG[catalog_key]
    return (
        "This question is outside the scope of this academic policy assistant. "
        f"For {topic_desc}, please contact the {entry['office']}."
    )


_OOS_REDIRECT_REFUSAL = (
    "This question is outside the scope of this academic policy assistant. "
    "Please contact the appropriate UNC Charlotte office for assistance."
)

_OOS_GENERIC_REFUSAL = (
    "This assistant only supports UNC Charlotte academic policy questions "
    "grounded in approved university sources. It does not act as a general "
    "document-chat assistant."
)

# _mentions() matches whole words and plurals. Any other form of a word needs its own entry.
_OOS_RULES: list[tuple[list[str], str, str | None]] = [
    (
        ["immigration", "sevis", "isso"],
        _oos_refusal("isso", "immigration, visa, or ISSO-related topics"),
        "isso",
    ),
    (
        ["financial aid", "fafsa", "scholarship"],
        _oos_refusal("financial_aid", "financial aid inquiries"),
        "financial_aid",
    ),
    (
        ["tuition", "payment deadline", "billing", "due date",
         "student accounts", "bursar"],
        _oos_refusal("student_accounts", "tuition, billing, or payment questions"),
        "student_accounts",
    ),
    (
        ["refund", "refunded", "refundable"],
        _oos_refusal("student_accounts", "refund inquiries"),
        "student_accounts",
    ),
    (
        ["housing", "dorm", "dormitory", "dormitories", "residence hall", "meal plan", "dining"],
        _oos_refusal("housing", "housing or dining questions"),
        "housing",
    ),
    (
        ["medical advice", "health care", "healthcare", "medical treatment",
         "mental health counseling", "counseling", "mental health"],
        _OOS_REDIRECT_REFUSAL,
        None,
    ),
    (
        ["parking", "transportation", "shuttle", "bus",
         "student clubs", "student organizations",
         "recreation", "recreational", "gym", "gymnasium", "intramural"],
        _OOS_REDIRECT_REFUSAL,
        None,
    ),
]

_OOS_WORDS_ISSO_RE = re.compile(r"\b(?:opt|cpt|visa)\b", re.IGNORECASE)
_OOS_WORDS_GENERIC_RE = re.compile(r"\b(?:grants?|loans?)\b", re.IGNORECASE)

# Some listed words also have an ordinary meaning. _without_ordinary_uses() cuts them out then.
# docs/journey/system-journey.html has a copy of these patterns, and a test compares them.
#
# Verbs: "opt out", "my daughter can opt to", "the dean may grant an extension". A word such as "for"
# or "any" in front makes it a noun: "apply for opt in May", "any grants students can get".
_ORDINARY_VERBS_RE = re.compile(
    r"\bopt(?:[\s-]+out|-in)\b"
    r"|\b((?!(?:an?|the|any|my|your|what|which|there|is|are|does|have|get|find|use|start|of|for|from|on|with"
    r"|about|after|before|pell|research|travel|stem)\b)\w+\s+)"
    r"(?:opt(?=\s+(?:in|into|for|to|not)\b)"
    r"|grants?(?=\s+(?:me|us|them|students?|an?|one|two|the|my|any|more|extra|transfer|retroactive|advanced"
    r"|credits?|degrees?|permission|approval|exceptions?|extensions?|waivers?|withdrawals?|readmission)\b))"
)
# A due date is a matter for Student Accounts only if the question is about money.
_MONEY = ["pay", "paid", "paying", "payment", "bill", "fee", "balance", "deposit", "account", "owe", "money"]
# Health can be the reason for an academic matter, such as a withdrawal. A person who looks for help
# is still refused and sent on: "mental health support", "the counseling center".
_HEALTH_REASON_RE = re.compile(
    r"\b(?:mental health|medical treatment)\b(?!\s+(?:support|services?|resources?|help|care|center|clinic"
    r"|on campus)\b)|\bin counseling\b"
)
_ACADEMIC_MATTER_RE = re.compile(
    r"\b(?:withdr[ae]w\w*|drop(?:ping)?\s+(?:an?|the|my|this|all|out|class(?:es)?|courses?)|late drop"
    r"|incompletes?|extensions?|extenuating|leave of absence|appeal(?:s|ing)?|petition(?:s|ing)?|readmi\w+"
    r"|repeat\w*|retak\w+|suspended|suspension|probation|good standing|thesis|dissertation|overload"
    r"|integrity|pass.no credit)\b"
)

_NOT_FOUND_PHRASES = [
    "dress code",
    "parking ticket", "parking fine",
    "library late fee", "library fee",
]

_GENERIC_UPLOAD_PHRASES = [
    "talk about the uploaded",
    "tell me about the uploaded",
    "tell me about this pdf",
    "tell me about this document",
    "tell me about the pdf",
    "tell me about the document",
    "summarize the uploaded",
    "summarize the pdf",
    "summarize the document",
    "summarize the file",
    "summarize this pdf",
    "summarize this document",
    "what is in the pdf",
    "what's in the pdf",
    "what is in this pdf",
    "what's in this pdf",
    "what is in the document",
    "what's in the document",
    "what is in this document",
    "what is in the file",
    "what is this pdf",
    "what is this document about",
    "what is this document",
    "what is this pdf about",
    "describe the uploaded",
    "describe this pdf",
    "describe this document",
    "read the uploaded",
    "tell me what the pdf says",
    "tell me what the document says",
    "tell me what this pdf says",
    "tell me what this document says",
]


def _mentions(phrases: list[str], text: str) -> bool:
    """Match whole words, also in the plural: "bus" finds "buses", not "business"."""
    return re.search(rf"\b(?:{'|'.join(map(re.escape, phrases))})(?:e?s)?\b", text) is not None


def _without_ordinary_uses(text: str) -> str:
    """Cut out the listed words that the question uses in their ordinary meaning."""
    text = _ORDINARY_VERBS_RE.sub(r"\1", text)
    if not _mentions(_MONEY, text):
        text = text.replace("due date", " ")
    if _ACADEMIC_MATTER_RE.search(text):
        text = _HEALTH_REASON_RE.sub(" ", text)
    return text


def classify_query_scope(
    question: str,
    conversation_history: list[dict] | None = None,
) -> tuple[str, str, str | None]:
    """Classify a question before retrieval.

    Returns (label, refusal_message, catalog_key) where label is one of:
    - ``"allowed"``
    - ``"greeting"``
    - ``"not_found_topic"``
    - ``"out_of_scope_refusal"``
    - ``"input_invalid"``
    """
    question = question.replace(" ", " ").replace(" ", " ").replace("\x00", "")

    if len(question) > MAX_QUESTION_CHARS:
        return (
            "input_invalid",
            "Your question is too long. Please keep questions under "
            "500 characters for accurate policy answers.",
            None,
        )

    stripped = question.strip()
    lower = stripped.lower()

    if _GREETING_RE.match(stripped) or _HELP_RE.match(stripped):
        return "greeting", "", None

    if _mentions(_NOT_FOUND_PHRASES, lower):
        return "not_found_topic", "", None

    text = _without_ordinary_uses(lower)
    for phrases, msg, catalog_key in _OOS_RULES:
        if _mentions(phrases, text):
            return "out_of_scope_refusal", msg, catalog_key

    if _OOS_WORDS_ISSO_RE.search(text):
        if not conversation_history or not _context_scope_check(
            question, conversation_history
        ):
            return (
                "out_of_scope_refusal",
                _oos_refusal("isso", "immigration, visa, or ISSO-related topics"),
                "isso",
            )

    if _OOS_WORDS_GENERIC_RE.search(text):
        if not conversation_history or not _context_scope_check(
            question, conversation_history
        ):
            return "out_of_scope_refusal", _OOS_REDIRECT_REFUSAL, None

    if _mentions(_GENERIC_UPLOAD_PHRASES, lower):
        return "out_of_scope_refusal", _OOS_GENERIC_REFUSAL, None

    return "allowed", "", None


def _context_scope_check(
    question: str,
    conversation_history: list[dict] | None = None,
) -> bool:
    """Returns True if question is in scope given conversation context."""
    if not conversation_history:
        return True

    history = conversation_history[-HISTORY_SCOPE_CHECK:]
    context_str = "\n".join(
        f"{m['role'].upper()}: {m['content'][:SCOPE_CONTENT_TRUNCATION]}"
        for m in history
    )
    safe_question = (
        question[:MAX_QUESTION_CHARS]
        .replace("\n", " ").replace("\r", "")
        .replace(" ", " ").replace(" ", " ").replace("\x00", "")
        .strip()
    )
    prompt = (
        f"Conversation so far:\n{context_str}\n\n"
        f"New question: {safe_question}\n\n"
        f"Is this question about UNC Charlotte academic policies "
        f"(grading, GPA, academic standing, graduation, grade appeals)? "
        f"Reply with only: yes or no"
    )
    try:
        client = get_anthropic_client()
        response = client.messages.create(
            model=_SCOPE_MODEL,
            max_tokens=SCOPE_CHECK_MAX_TOKENS,
            temperature=0,
            messages=[{"role": "user", "content": prompt}]
        )
        log_api_usage(response, call_type="scope_check")
        answer = response.content[0].text.strip().lower()
        return answer.startswith("yes")
    except (anthropic.APIError, anthropic.APIConnectionError) as e:
        logger.warning("Context scope check failed, allowing by default: %s", e)
        return True


# ---------------------------------------------------------------------------
# Pipeline-phase adapter
# ---------------------------------------------------------------------------

@dataclass
class ScopeResult:
    """Structured result returned by the scope() pipeline adapter for non-allowed queries."""
    label: str
    response: str = ""
    redirect: dict[str, str] | None = None
    catalog_key: str | None = None


def scope(
    question: str,
    history: list[dict] | None = None,
) -> ScopeResult | None:
    """Pipeline-phase adapter for scope classification.

    Returns ``None`` when the query is allowed (caller falls through to retrieve).
    Returns a ``ScopeResult`` for any early-exit case (greeting, refusal, invalid input).
    """
    label, message, catalog_key = classify_query_scope(question, history)

    if label == "allowed":
        return None

    if label == "greeting":
        return ScopeResult(
            label="greeting",
            response=GREETING_RESPONSE,
            redirect=None,
            catalog_key=None,
        )

    if label == "not_found_topic":
        from src.constants import NOT_FOUND_RESPONSE
        return ScopeResult(
            label="not_found_topic",
            response=NOT_FOUND_RESPONSE,
            redirect=None,
            catalog_key=None,
        )

    if label == "input_invalid":
        return ScopeResult(
            label="input_invalid",
            response=message,
            redirect=None,
            catalog_key=None,
        )

    # out_of_scope_refusal
    return ScopeResult(
        label="out_of_scope_refusal",
        response=message,
        redirect=REDIRECT_CATALOG[catalog_key] if catalog_key else None,
        catalog_key=catalog_key,
    )
