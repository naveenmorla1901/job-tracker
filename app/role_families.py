"""
Role families for the "newest jobs" view and new-job alerts.

These are finer than ``app.role_categories`` (which lumps everything AI into
"AI / ML") so the dashboard and alerts can pick, say, only LLM / GenAI and
MLOps postings. Like the categories, families are read from the job *title*
only and ignore the resume match score entirely.
"""
import re
from typing import Dict, Iterable, List, Optional

from app.role_categories import EXCLUDE_PATTERNS

DATA_SCIENCE = "Data Science"
MACHINE_LEARNING = "Machine Learning"
AI_ENGINEER = "AI Engineer"
MLOPS = "MLOps"
LLM_GENAI = "LLM / GenAI"
DATA_ANALYTICS = "Data / Analytics"

# A title can belong to several families ("ML Platform Engineer, LLM").
FAMILY_PATTERNS: Dict[str, List[str]] = {
    DATA_SCIENCE: [
        r"data[\s-]+scien",
        r"decision\s+scien",
        r"\bstatisticians?\b",
        r"quantitative\s+(analyst|researcher|scientist)",
        r"\bquant\b",
    ],
    MACHINE_LEARNING: [
        r"machine[\s-]+learning",
        r"\bml\b",
        r"deep\s+learning",
        r"computer\s+vision",
        r"\bnlp\b",
        r"natural\s+language",
        r"reinforcement\s+learning",
        r"neural\s+net",
        r"applied\s+scientist",
        r"ai/ml|ml/ai",
        r"recommend(er|ation)\s+(system|engineer|scientist)",
    ],
    AI_ENGINEER: [
        r"\bai\b",
        r"\ba\.i\.",
        r"artificial\s+intelligence",
        r"\bagentic\b",
        r"\bai\s+agents?\b",
    ],
    MLOPS: [
        r"\bml\s*ops\b",
        r"\bllm\s*ops\b",
        r"\bai\s*ops\b",
        r"\b(ml|machine[\s-]+learning|ai)\s+(platform|infrastructure|infra|systems)\b",
        r"model\s+(deployment|serving|ops|platform)",
    ],
    LLM_GENAI: [
        r"\bllms?\b",
        r"large\s+language",
        r"gen(erative)?[\s-]?ai\b",
        r"generative",
        r"foundation\s+models?",
        r"\brag\b",
        r"prompt\s+engineer",
        r"\bgpt\b",
    ],
    DATA_ANALYTICS: [
        r"data\s+engineer",
        r"analytics\s+engineer",
        r"data\s+analy",
        r"big\s+data",
        r"business\s+intelligence",
        r"\bbi\s+(developer|analyst|engineer)",
        r"data\s+(platform|pipeline|warehouse)",
        r"data\s+architect",
        r"analytics\s+(analyst|manager|consultant|specialist|lead)",
        r"insights\s+analyst",
    ],
}

FAMILIES = list(FAMILY_PATTERNS)

# The DS / ML / AI view: everything except the broader data/analytics family.
DEFAULT_FAMILIES = [DATA_SCIENCE, MACHINE_LEARNING, AI_ENGINEER, MLOPS, LLM_GENAI]

_FAMILY_RE = {
    name: re.compile("|".join(patterns), re.IGNORECASE)
    for name, patterns in FAMILY_PATTERNS.items()
}
_EXCLUDE_RE = re.compile("|".join(EXCLUDE_PATTERNS), re.IGNORECASE)


def classify_family(title: Optional[str]) -> List[str]:
    """Return the role families a job title belongs to (empty when none)."""
    if not title or _EXCLUDE_RE.search(title):
        return []
    return [name for name, pattern in _FAMILY_RE.items() if pattern.search(title)]


def unknown_families(names: Iterable[str]) -> List[str]:
    return sorted(set(names) - set(FAMILIES))
