"""
Context extraction, question generation, and answer validation services
for the LockIn Context-Aware Pop-Up Quiz.
"""

import json
import logging
import os
import random
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QThread, Signal

from src import config
from src.models.document_model import DocumentItem
from src.models.quiz_model import QuizQuestion, QuizResult
from src.services.ai_service import GeminiService
from src.services.file_service import FileService


def get_quiz_logger(name: str = "lockin.quiz") -> logging.Logger:
    """Returns a console-enabled logger for LockIn Quiz events without duplicating output."""
    quiz_root = logging.getLogger("lockin.quiz")
    if not quiz_root.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("[LockIn Quiz] %(message)s"))
        quiz_root.addHandler(handler)
        quiz_root.setLevel(logging.INFO)
        quiz_root.propagate = False
    return logging.getLogger(name)


logger = get_quiz_logger("lockin.quiz.service")

_STOPWORDS = {
    "what", "which", "when", "where", "why", "how", "who", "does", "do", "did",
    "is", "are", "was", "were", "the", "a", "an", "of", "in", "on", "at", "to",
    "for", "by", "with", "from", "into", "about", "that", "this", "these",
    "those", "according", "document", "text", "material", "studied", "excerpt",
    "following", "statement", "statements", "best", "describes", "describe",
    "true", "main", "effect", "primarily", "most", "accurately", "based",
}


@dataclass
class DocumentContext:
    document_name: str
    file_type: str
    location_label: str
    text: str


_ARTIFACT_CHARS_RX = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\u200b-\u200f\ufeff\ufffd\ue000-\uf8ff"
    r"\u25a0-\u25ff\u2713-\u2718\u27a1-\u27be\u2022\u2023\u25e6\u25aa\u25ab\u25cf\u25cb\u25c6\u25c7\u2756]"
)
_EXERCISE_LINE_RX = re.compile(
    r"^(?:q\.?\s*\d+|question\s*\d+|problem\s*\d+|exercise\s*\d+|example\s*\d+|"
    r"ex\.?\s*\d+|fig(?:ure)?\.?\s*\d+|table\s*\d+|ans(?:wer)?\.?:|sol(?:ution)?\.?:|"
    r"(?:find|calculate|compute|determine|evaluate|solve|prove|draw|plot|obtain|sketch)\s+"
    r"(?:the\s+)?(?:output|value|weights?|error|net|response|transfer|solution)\b)",
    re.IGNORECASE,
)
_DANGLING_END_WORDS = {
    "the", "a", "an", "of", "in", "on", "at", "to", "for", "with", "by", "from",
    "into", "about", "and", "or", "but", "as", "is", "are", "was", "were", "be",
    "that", "which", "who", "whom", "whose", "where", "when", "if", "than", "such",
}


def clean_document_text(raw_text: str) -> str:
    """Normalizes extracted document text and strips PDF bullet/symbol artifacts."""
    if not raw_text:
        return ""
    text = _ARTIFACT_CHARS_RX.sub(" ", raw_text)
    # Rejoin words hyphenated across PDF line breaks
    text = re.sub(r"([A-Za-z])-\s*\n\s*([A-Za-z])", r"\1\2", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[#*_`~]{2,}", " ", text)
    # Strip stray leading list markers ('o ', '- ', '* ') per line while preserving [Page X]
    cleaned_lines: List[str] = []
    for line in text.splitlines():
        s = re.sub(r"[ \t]+", " ", line).strip()
        if not s:
            cleaned_lines.append("")
            continue
        if not re.match(r"^\[(Page|Slide)\s+\d+", s, re.IGNORECASE):
            s = re.sub(r"^(?:[\-\*\+]+|o(?=\s+[A-Z])|\(\d+\))\s+", "", s).strip()
        cleaned_lines.append(s)
    text = "\n".join(cleaned_lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _content_tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {w for w in words if len(w) >= 3 and w not in _STOPWORDS}


def is_question_duplicate(candidate: str, previous_questions: List[str]) -> bool:
    """Checks if a candidate question is substantially similar to previously asked questions."""
    cand_norm = re.sub(r"\s+", " ", (candidate or "").strip().lower())
    if not cand_norm:
        return True
    cand_tokens = _content_tokens(cand_norm)

    for prev in previous_questions:
        prev_norm = re.sub(r"\s+", " ", (prev or "").strip().lower())
        if cand_norm == prev_norm:
            return True
        prev_tokens = _content_tokens(prev_norm)
        if not cand_tokens or not prev_tokens:
            continue
        intersection = len(cand_tokens & prev_tokens)
        union = len(cand_tokens | prev_tokens)
        jaccard = intersection / float(union) if union else 0.0
        min_len = min(len(cand_tokens), len(prev_tokens))
        overlap_ratio = intersection / float(min_len) if min_len else 0.0
        if jaccard >= 0.55 or (min_len >= 2 and overlap_ratio >= 0.75):
            return True
    return False


class DocumentContextProvider:
    """
    Collects cleaned, prioritized study context from the active document
    (including current PDF page & surrounding pages when available).
    """

    def __init__(
        self,
        get_active_document: Callable[[], Optional[DocumentItem]],
        get_uploaded_files: Callable[[], List[DocumentItem]],
        get_pdf_viewer: Optional[Callable[[], object]] = None,
        get_text_scroll_ratio: Optional[Callable[[], float]] = None,
    ):
        self._get_active_document = get_active_document
        self._get_uploaded_files = get_uploaded_files
        self._get_pdf_viewer = get_pdf_viewer
        self._get_text_scroll_ratio = get_text_scroll_ratio

    def get_context(self, chunk_offset_hint: int = 0) -> Optional[DocumentContext]:
        active_doc = self._get_active_document()
        if active_doc is not None:
            return self._extract_for_document(active_doc, chunk_offset_hint)

        # If no document is actively selected, pick the first uploaded doc with usable text
        for doc in self._get_uploaded_files():
            ctx = self._extract_for_document(doc, chunk_offset_hint)
            if ctx is not None:
                return ctx
        return None

    def _extract_for_document(
        self, doc: DocumentItem, chunk_offset_hint: int = 0
    ) -> Optional[DocumentContext]:
        path = Path(doc.file_path)
        if not path.exists() or not path.is_file():
            return None

        ext = path.suffix.lower()
        file_type = doc.file_type.upper()

        if file_type == "IMAGE" or ext in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
            # No OCR engine exists in the project; gracefully skip image-only docs
            return None

        if file_type == "VIDEO" or ext in {".mp4", ".mkv", ".avi", ".mov"}:
            return None

        if file_type == "PDF" or ext == ".pdf":
            return self._extract_pdf_context(doc, chunk_offset_hint)

        if ext == ".pptx" or file_type == "PRESENTATION":
            slides = FileService.extract_pptx_slides(doc.file_path)
            return self._select_paged_context(
                doc, slides, unit_name="Slide", chunk_offset_hint=chunk_offset_hint
            )

        if ext == ".docx":
            raw_text = FileService.extract_docx_text(doc.file_path)
            if not raw_text.strip():
                return None
            return self._select_text_chunk(doc, raw_text, chunk_offset_hint)

        if ext in {".doc", ".ppt"}:
            # Legacy binary formats without an installed parser cannot be cleanly read
            return None

        content_type, content_data = FileService.read_document_content(doc.file_path)
        if content_type in {"text", "markdown"} and content_data:
            return self._select_text_chunk(doc, content_data, chunk_offset_hint)

        return None

    def _extract_pdf_context(
        self, doc: DocumentItem, chunk_offset_hint: int = 0
    ) -> Optional[DocumentContext]:
        pdf_viewer = self._get_pdf_viewer() if self._get_pdf_viewer else None

        # Prefer live PdfViewerWidget state (already loaded + tracks current_page)
        if pdf_viewer is not None and getattr(pdf_viewer, "total_pages", 0) > 0:
            active_viewer_path = getattr(
                getattr(self._get_active_document(), "file_path", None), "__str__", lambda: ""
            )()
            if os.path.normpath(active_viewer_path) == os.path.normpath(doc.file_path):
                total_pages = getattr(pdf_viewer, "total_pages", 0)
                current_p = getattr(pdf_viewer, "current_page", 0) + 1
                best_ctx: Optional[DocumentContext] = None
                prev_range: Optional[Tuple[int, int]] = None

                # Progressive window expansion: ±1 -> ±3 -> ±5 -> ±8 (without reading all pages)
                radii = (1, 3, 5, 8)
                for r_idx, radius in enumerate(radii):
                    start_p, end_p, page_tuples = pdf_viewer.get_context_pages(radius=radius)
                    if prev_range == (start_p, end_p):
                        continue
                    prev_range = (start_p, end_p)

                    ordered = sorted(
                        page_tuples,
                        key=lambda item: (0 if item[0] == current_p else abs(item[0] - current_p), item[0]),
                    )
                    combined_parts = [
                        f"[Page {p_num}{' (Currently Viewing)' if p_num == current_p else ''}]\n{clean_document_text(txt)}"
                        for p_num, txt in ordered
                        if clean_document_text(txt)
                    ]
                    combined = "\n\n".join(combined_parts)[: config.QUIZ_CONTEXT_WINDOW_CHARS]
                    loc = f"Page {current_p}" if start_p == end_p else f"Pages {start_p}–{end_p}"
                    logger.info(
                        "Context extraction: pages %s-%s, %d chars.",
                        start_p,
                        end_p,
                        len(combined),
                    )

                    if self._is_usable_text(combined):
                        best_ctx = DocumentContext(
                            document_name=doc.name,
                            file_type="PDF",
                            location_label=loc,
                            text=combined,
                        )

                    if self._has_rich_context(combined) or (start_p <= 1 and end_p >= total_pages):
                        break

                    if r_idx < len(radii) - 1:
                        logger.info("Context deemed insufficient; expanding context.")

                if best_ctx is not None:
                    return best_ctx

        # Fallback: extract pages directly from disk (also progressively around start/offset)
        pages = FileService.extract_pdf_pages(doc.file_path)
        return self._select_paged_context(
            doc, pages, unit_name="Page", chunk_offset_hint=chunk_offset_hint
        )

    @staticmethod
    def _has_rich_context(text: str) -> bool:
        if not text or len(text.strip()) < config.QUIZ_TARGET_CONTEXT_CHARS:
            return False
        words = re.findall(r"[A-Za-z0-9]+", text)
        return len(words) >= 120

    def _select_paged_context(
        self,
        doc: DocumentItem,
        pages: List[str],
        unit_name: str,
        chunk_offset_hint: int = 0,
    ) -> Optional[DocumentContext]:
        non_empty = [
            (idx + 1, clean_document_text(txt))
            for idx, txt in enumerate(pages)
            if clean_document_text(txt)
        ]
        if not non_empty:
            return None

        window_size = min(5, len(non_empty))
        start_pos = (chunk_offset_hint * max(1, window_size - 1)) % len(non_empty)
        selected = []
        for offset in range(window_size):
            selected.append(non_empty[(start_pos + offset) % len(non_empty)])

        # Deduplicate while preserving ascending page/slide order
        seen = set()
        ordered = []
        for num, txt in sorted(selected, key=lambda x: x[0]):
            if num not in seen:
                seen.add(num)
                ordered.append((num, txt))

        combined = "\n\n".join(
            f"[{unit_name} {num}]\n{txt}" for num, txt in ordered
        )[: config.QUIZ_CONTEXT_WINDOW_CHARS]

        if not self._is_usable_text(combined):
            return None

        first_num, last_num = ordered[0][0], ordered[-1][0]
        loc = f"{unit_name} {first_num}" if first_num == last_num else f"{unit_name}s {first_num}–{last_num}"
        return DocumentContext(
            document_name=doc.name,
            file_type=doc.file_type,
            location_label=loc,
            text=combined,
        )

    def _select_text_chunk(
        self, doc: DocumentItem, raw_text: str, chunk_offset_hint: int = 0
    ) -> Optional[DocumentContext]:
        cleaned = clean_document_text(raw_text)
        if not self._is_usable_text(cleaned):
            return None

        max_chars = config.QUIZ_CONTEXT_WINDOW_CHARS
        if len(cleaned) <= max_chars:
            return DocumentContext(
                document_name=doc.name,
                file_type=doc.file_type,
                location_label="Document excerpt",
                text=cleaned,
            )

        scroll_ratio = 0.0
        if self._get_text_scroll_ratio:
            try:
                scroll_ratio = max(0.0, min(1.0, float(self._get_text_scroll_ratio())))
            except Exception:
                scroll_ratio = 0.0

        # Prioritize user's current scroll region on first quiz, then rotate sections
        if chunk_offset_hint == 0 and scroll_ratio > 0.0:
            center = int(scroll_ratio * len(cleaned))
            start = max(0, min(len(cleaned) - max_chars, center - max_chars // 3))
        else:
            step = max(1, max_chars // 2)
            max_start = max(1, len(cleaned) - max_chars)
            start = (chunk_offset_hint * step) % max_start

        chunk = cleaned[start : start + max_chars]
        section_idx = (start // max(1, max_chars // 2)) + 1
        return DocumentContext(
            document_name=doc.name,
            file_type=doc.file_type,
            location_label=f"Section {section_idx}",
            text=chunk,
        )

    @staticmethod
    def _is_usable_text(text: str) -> bool:
        if not text or len(text.strip()) < config.QUIZ_MIN_CONTEXT_CHARS:
            return False
        words = re.findall(r"[A-Za-z0-9]+", text)
        return len(words) >= 15


class QuestionGenerator:
    """
    Generates 1 context-grounded 4-option MCQ from extracted document text.
    Uses Gemini when configured, with a strict local document-grounded fallback.
    Returns None if no meaningful non-repeated question can be produced.
    """

    @classmethod
    def generate(
        cls,
        doc_context: DocumentContext,
        previous_questions: Optional[List[str]] = None,
        target_type: Optional[str] = None,
        tested_concepts: Optional[Dict[str, List[str]]] = None,
    ) -> Optional[QuizQuestion]:
        prev_list = list(previous_questions or [])
        tested_map = {k.lower(): list(v) for k, v in (tested_concepts or {}).items()}
        desired_type = (target_type or "CONCEPTUAL").upper()
        if desired_type not in {"RECALL", "CONCEPTUAL", "APPLICATION"}:
            desired_type = "CONCEPTUAL"

        api_key = GeminiService.get_api_key()

        if api_key:
            try:
                question = cls._generate_via_gemini(
                    doc_context, prev_list, api_key, desired_type, tested_map
                )
                if question is not None:
                    logger.info("Question type: %s", question.question_type)
                    logger.info("Candidate question generated: %s", question.question)
                    ok, reason = cls.validate_question(question, doc_context, prev_list)
                    if ok:
                        logger.info("Correct answer grounded in document: %s", question.options[question.correct_index])
                        logger.info("Distractors generated: 3")
                        logger.info("Question validation: PASSED")
                        return question
                    logger.info("Question validation: FAILED - %s", reason)
            except Exception as e:
                logger.warning("Gemini quiz generation unavailable (%s); trying local fallback.", e)

        return cls._generate_locally(doc_context, prev_list, desired_type, tested_map)

    @classmethod
    def _generate_via_gemini(
        cls,
        doc_context: DocumentContext,
        previous_questions: List[str],
        api_key: str,
        target_type: str = "CONCEPTUAL",
        tested_concepts: Optional[Dict[str, List[str]]] = None,
    ) -> Optional[QuizQuestion]:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)

        history_block = (
            "\n".join(f"- {q}" for q in previous_questions[-12:])
            if previous_questions
            else "None yet."
        )
        concepts_block = (
            "\n".join(f"- {c}: tested as {', '.join(types)}" for c, types in (tested_concepts or {}).items())
            if tested_concepts
            else "None yet."
        )

        type_guidance = {
            "RECALL": (
                "Create a RECALL question testing key facts, definitions, named algorithms, or components directly stated in the excerpt."
            ),
            "CONCEPTUAL": (
                "Create a CONCEPTUAL UNDERSTANDING question testing WHY or HOW a concept works, its main purpose, "
                "cause-and-effect, or what would happen if a component were removed — grounded in the excerpt's explanation."
            ),
            "APPLICATION": (
                "Create an APPLICATION / REASONING question presenting a simple scenario, a 'what if X changes' prediction, "
                "or selecting the appropriate approach/behavior based strictly on the excerpt."
            ),
        }[target_type]

        system_prompt = (
            "You are LockIn Quiz, a smart study comprehension assistant. "
            "Generate ONE 4-option multiple-choice question grounded EXCLUSIVELY in the provided study excerpt.\n"
            f"Target Question Type: {target_type}\n"
            f"{type_guidance}\n"
            "Rules:\n"
            "1. Prioritize concepts from the currently viewed page if marked '(Currently Viewing)'.\n"
            "2. NEVER ask meta-questions like document title, file name, author, or page number.\n"
            "3. NEVER use outside knowledge or unsupported assumptions.\n"
            "4. NEVER reveal the answer in the question wording.\n"
            "5. Make the 3 distractors realistic conceptual misunderstandings in the same domain — NOT absurd or obviously fake.\n"
            "6. Do NOT repeat or paraphrase previous questions. If a concept was already tested via RECALL, test it from a CONCEPTUAL or APPLICATION angle instead.\n"
            "7. For CONCEPTUAL/APPLICATION questions, the explanation must briefly explain WHY the answer is correct based on the document.\n"
            "8. If the excerpt lacks sufficient content, return {\"skip\": true}.\n"
            "Return valid JSON ONLY with keys: "
            "{\"skip\": false, \"question_type\": \"RECALL|CONCEPTUAL|APPLICATION\", \"concept\": str, "
            "\"question\": str, \"options\": [str, str, str, str], \"correct_index\": int, \"explanation\": str}."
        )

        user_prompt = (
            f"Document: {doc_context.document_name} ({doc_context.location_label})\n\n"
            f"Previously tested concepts & angles:\n{concepts_block}\n\n"
            f"Previously asked questions (do NOT repeat or paraphrase):\n{history_block}\n\n"
            f"Study Material Excerpt:\n{doc_context.text}"
        )

        response = client.models.generate_content(
            model=GeminiService.get_model(),
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                temperature=0.4,
            ),
        )

        raw = (getattr(response, "text", "") or "").strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL).strip()

        data = json.loads(raw)
        if data.get("skip"):
            logger.info("Quiz skipped by model: %s", data.get("reason", "insufficient content"))
            return None

        q_type = str(data.get("question_type", target_type)).strip().upper()
        if q_type not in {"RECALL", "CONCEPTUAL", "APPLICATION"}:
            q_type = target_type
        concept_key = str(data.get("concept", "")).strip().lower()
        question_text = str(data.get("question", "")).strip()
        options = [str(o).strip() for o in data.get("options", []) if str(o).strip()]
        correct_index = data.get("correct_index", -1)
        explanation = str(data.get("explanation", "")).strip()

        if (
            not question_text
            or len(options) != 4
            or len({o.lower() for o in options}) != 4
            or not isinstance(correct_index, int)
            or not (0 <= correct_index < 4)
            or not explanation
        ):
            logger.warning("Invalid quiz payload received from Gemini.")
            return None

        if is_question_duplicate(question_text, previous_questions):
            logger.info("Discarded duplicate Gemini quiz question: %s", question_text)
            return None

        # Shuffle options so the correct answer position varies naturally
        correct_text = options[correct_index]
        indexed_opts = list(options)
        random.shuffle(indexed_opts)
        new_correct_index = indexed_opts.index(correct_text)

        return QuizQuestion(
            question=question_text,
            options=indexed_opts,
            correct_index=new_correct_index,
            explanation=explanation,
            source_doc_name=doc_context.document_name,
            source_location=doc_context.location_label,
            question_type=q_type,
            concept_key=concept_key,
        )

    _DOMAIN_CATALOG = {
        "neural_control": {
            "keywords": {
                "neural", "network", "networks", "perceptron", "backpropagation", "gradient",
                "activation", "sigmoid", "relu", "tanh", "synaptic", "weight", "weights",
                "bias", "hidden", "layer", "layers", "control", "controller", "feedback",
                "plant", "pid", "adaptive", "training", "epoch", "feedforward", "recurrent",
                "rbf", "radial", "mlp", "supervised", "unsupervised", "nonlinear",
            },
            "terms": [
                "Simulated Annealing",
                "Principal Component Analysis",
                "K-Means Clustering",
                "Kalman Filtering",
                "Markov Decision Process",
                "Support Vector Regression",
                "Decision Tree Pruning",
                "Naive Bayes Classification",
                "Dynamic Programming Table",
                "Gaussian Mixture Model",
            ],
            "statements": [
                "Eliminates feedback connections by relying solely on static open-loop lookup tables",
                "Clusters unlabeled samples into fixed partitions without iterative error correction",
                "Replaces adaptive parameter updates with constant non-tunable gain coefficients",
                "Forces all intermediate representations to remain strictly linear across every stage",
                "Removes training error evaluation and assigns random fixed outputs to each input",
                "Stores raw sensor histories in relational tables instead of learning input-output mappings",
                "Requires manual rule enumeration for every possible disturbance rather than adaptation",
                "Prevents convergence by discarding error gradients during parameter adjustments",
            ],
        },
        "economics": {
            "keywords": {
                "elasticity", "demand", "supply", "price", "market", "equilibrium", "consumer",
                "producer", "surplus", "utility", "marginal", "cost", "revenue", "deadweight",
                "tax", "monopoly", "oligopoly", "gdp", "inflation",
            },
            "terms": [
                "Fiscal Multiplier",
                "Liquidity Preference",
                "Purchasing Power Parity",
                "Comparative Advantage",
                "Phillips Curve",
                "Gini Coefficient",
                "Lorenz Curve",
                "Ricardian Equivalence",
            ],
            "statements": [
                "Fixes market quantity regardless of changes in buyer willingness to pay",
                "Assumes zero opportunity cost whenever resources are reallocated between goods",
                "Requires central price controls to eliminate all shifts in consumer preferences",
                "Measures historical accounting depreciation rather than marginal responsiveness",
                "Prevents firms from adjusting output even when marginal cost falls below price",
                "Guarantees identical consumer utility across all income levels and price ratios",
            ],
        },
        "software_cs": {
            "keywords": {
                "algorithm", "complexity", "database", "sql", "thread", "process", "memory",
                "cache", "graph", "tree", "hash", "protocol", "network", "compiler", "api",
                "object", "class", "function", "recursion", "sorting", "binary",
            },
            "terms": [
                "Bloom Filter",
                "Skip List",
                "Trie Traversal",
                "Topological Sort",
                "Semaphore Lock",
                "B+ Tree Index",
                "Consistent Hashing",
                "Paxos Consensus",
            ],
            "statements": [
                "Executes instructions sequentially without allocating stack frames or state",
                "Discards indexing metadata and scans every record linearly on each lookup",
                "Prevents concurrent access by terminating worker threads upon resource contention",
                "Bypasses input validation and stores unparsed binary streams as plain text",
                "Guarantees constant memory usage by dropping intermediate computation results",
                "Replaces deterministic state transitions with unseeded random branching",
            ],
        },
        "general_stem": {
            "keywords": set(),
            "terms": [
                "Fourier Transform",
                "Monte Carlo Simulation",
                "Dimensional Analysis",
                "Bayesian Inference",
                "Spectral Decomposition",
                "Linear Regression",
                "Stochastic Process",
                "Hypothesis Testing",
            ],
            "statements": [
                "Relies exclusively on static assumptions without validating against observed behavior",
                "Treats all system variables as completely independent and uncoupled over time",
                "Ignores boundary constraints when generalizing behavior across operating regimes",
                "Replaces empirical or analytical structure with unverified trial-and-error guesses",
                "Assumes constant output regardless of changes in primary system inputs",
                "Prevents iterative refinement by locking initial estimates permanently",
            ],
        },
    }

    @staticmethod
    def _is_clean_text_fragment(text: str) -> Tuple[bool, str]:
        """Checks for PDF extraction artifacts, exercise prompts, labels, or broken syntax."""
        s = (text or "").strip()
        if not s:
            return False, "Empty text."
        if _ARTIFACT_CHARS_RX.search(s):
            return False, "Contains PDF artifact or bullet symbol."
        if _EXERCISE_LINE_RX.match(s):
            return False, "Contains exercise/question fragment from PDF."
        if re.search(r"\bQ\.?\s*\d+\b", s, re.IGNORECASE):
            return False, "Contains exercise question marker."
        if s.endswith((":", ";", ",", "-", "/")):
            return False, "Ends with incomplete punctuation."
        if re.match(r"^[A-Za-z0-9\s\-]{1,28}:\s", s):
            return False, "Contains raw section/label prefix before colon."
        if s.count("(") != s.count(")") or s.count("[") != s.count("]"):
            return False, "Contains unbalanced parentheses or brackets."
        if "http://" in s.lower() or "https://" in s.lower():
            return False, "Contains URL."
        last_word = re.findall(r"[A-Za-z]+", s)[-1].lower() if re.findall(r"[A-Za-z]+", s) else ""
        if last_word in _DANGLING_END_WORDS:
            return False, f"Ends with incomplete dangling word '{last_word}'."
        return True, "OK"

    @classmethod
    def _is_clean_option(cls, opt: str, allow_short_term: bool = False) -> Tuple[bool, str]:
        """Validates that a single answer option is clean, complete, and artifact-free."""
        s = (opt or "").strip()
        ok, reason = cls._is_clean_text_fragment(s)
        if not ok:
            return False, reason
        words = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-']*", s)
        alpha_words = [w for w in words if re.search(r"[A-Za-z]{2,}", w)]
        if not alpha_words:
            return False, "Option lacks readable words."
        if len(words) > 0 and (len(alpha_words) / float(len(words))) < 0.55:
            return False, "Option has excessive numeric or symbolic tokens."
        if allow_short_term:
            if len(s) < 2 or len(words) > 6:
                return False, "Invalid concept term length."
            return True, "OK"
        if len(s) < 12 or len(words) < 3:
            return False, "Statement option is too short or incomplete."
        return True, "OK"

    @classmethod
    def validate_question(
        cls,
        question: QuizQuestion,
        doc_context: DocumentContext,
        previous_questions: List[str],
    ) -> Tuple[bool, str]:
        """Validates format, grounding, option cleanliness, distractor quality, and uniqueness."""
        q_text = (question.question or "").strip()
        if len(q_text) < 15 or not q_text.endswith("?"):
            return False, "Question text is incomplete or not a clear question."

        lower_q = q_text.lower()
        if any(bad in lower_q for bad in ("file name", "filename", "title of this document", "what page is")):
            return False, "Question is a trivial meta-question."
        if re.search(r"\[(page|slide)\s+\d+", lower_q):
            return False, "Question contains raw page/slide marker."
        if _ARTIFACT_CHARS_RX.search(q_text) or _EXERCISE_LINE_RX.match(q_text):
            return False, "Question contains PDF artifact or exercise fragment."

        if is_question_duplicate(q_text, previous_questions):
            return False, "Question repeats or closely paraphrases a previous question."

        opts = [o.strip() for o in (question.options or []) if o and o.strip()]
        if len(opts) != 4:
            return False, f"Expected 4 options, got {len(opts)}."
        if len({o.lower() for o in opts}) != 4:
            return False, "Options contain duplicate choices."

        if not isinstance(question.correct_index, int) or not (0 <= question.correct_index < 4):
            return False, "Invalid correct_index."

        correct_opt = opts[question.correct_index]
        # Detect whether this question uses short concept-term answers or full-sentence/phrase answers
        is_term_style = (
            len(re.findall(r"[A-Za-z0-9]+", correct_opt)) <= 4
            and not correct_opt.endswith(".")
            and ("which concept" in lower_q or "which approach" in lower_q or "which algorithm" in lower_q)
        )
        for idx, opt in enumerate(opts):
            opt_ok, opt_reason = cls._is_clean_option(opt, allow_short_term=is_term_style)
            if not opt_ok:
                return False, f"Malformed option {idx + 1} ('{opt[:40]}'): {opt_reason}"

        doc_tokens = _content_tokens(doc_context.text)
        correct_tokens = _content_tokens(correct_opt)
        if not correct_tokens or len(correct_tokens & doc_tokens) == 0:
            return False, "Correct answer lacks clear lexical grounding in document context."

        if not (question.explanation or "").strip():
            return False, "Missing grounded explanation."

        # Ensure no distractor equals/contains the entire correct option or vice versa
        c_low = correct_opt.lower()
        for idx, opt in enumerate(opts):
            if idx == question.correct_index:
                continue
            o_low = opt.lower()
            if len(o_low) < 2:
                return False, "Distractor option is too short."
            if c_low == o_low or (len(c_low) > 12 and c_low in o_low) or (len(o_low) > 12 and o_low in c_low):
                return False, "A distractor overlaps too closely with the correct answer."

        # Conceptual & application validation: ensure underlying concept appears in context
        if (question.question_type or "").upper() in {"CONCEPTUAL", "APPLICATION"}:
            if question.concept_key:
                c_tokens = _content_tokens(question.concept_key)
                if c_tokens and len(c_tokens & doc_tokens) == 0:
                    return False, "Underlying concept is not present in extracted context."
            q_tokens = _content_tokens(q_text)
            if len(q_tokens & doc_tokens) == 0:
                return False, "Conceptual/application question lacks grounding in extracted context."

        return True, "OK"

    @classmethod
    def _infer_domain(cls, doc_context: DocumentContext) -> str:
        text_tokens = set(re.findall(r"[a-z]+", f"{doc_context.document_name} {doc_context.text}".lower()))
        best_domain = "general_stem"
        best_score = 0
        for domain_name, spec in cls._DOMAIN_CATALOG.items():
            if domain_name == "general_stem":
                continue
            score = len(text_tokens & spec["keywords"])
            if score > best_score:
                best_score = score
                best_domain = domain_name
        return best_domain

    @classmethod
    def _generate_locally(
        cls,
        doc_context: DocumentContext,
        previous_questions: List[str],
        target_type: str = "CONCEPTUAL",
        tested_concepts: Optional[Dict[str, List[str]]] = None,
    ) -> Optional[QuizQuestion]:
        """
        Document-grounded MCQ builder when Gemini is unavailable.
        Generates a balanced mix of RECALL, CONCEPTUAL, and APPLICATION questions
        grounded in the document, with plausible conceptual-misunderstanding distractors.
        """
        unit_items = cls._extract_informative_units_with_priority(doc_context.text)
        if not unit_items:
            logger.info("Question validation: FAILED - No readable study statements found in context.")
            return None

        domain_key = cls._infer_domain(doc_context)
        doc_terms = cls._extract_domain_terms(doc_context.text)
        tested_map = {k.lower(): [t.upper() for t in v] for k, v in (tested_concepts or {}).items()}

        # Tuple: (q_type, q_text, correct_opt, concept_key, src_unit, is_term, distractor_mode, is_current_page, explanation_why)
        candidates: List[Tuple[str, str, str, str, str, bool, str, bool, str]] = []

        def_pattern = re.compile(
            r"^(?P<subj>[A-Za-z0-9][A-Za-z0-9\s\-(),/]{2,55}?)\s+"
            r"(?P<verb>is defined as|refers to|measures|means|represents|denotes|describes|consists of|is a|is an|is the|are)\s+"
            r"(?P<pred>[^.;]{10,160})",
            re.IGNORECASE,
        )
        purpose_pattern = re.compile(
            r"^(?P<subj>[A-Za-z0-9][A-Za-z0-9\s\-(),/]{2,55}?)\s+"
            r"(?P<verb>is used to|is used for|enables|allows|helps|computes|approximates|minimizes|maximizes|maps|trains|updates|controls|models|causes|leads to|results in|increases|decreases|reduces|improves|prevents|requires|determines|affects|depends on|adjusts|propagates|uses|regulates|learns|classifies|predicts)\s+"
            r"(?P<pred>[^.;]{10,160})",
            re.IGNORECASE,
        )
        by_mechanism_rx = re.compile(r"\b(?:by|through|via|using)\s+(?P<mech>[a-zA-Z]+ing\b[^.;,]{6,120})", re.IGNORECASE)
        to_purpose_rx = re.compile(r"(?<!due )(?<!prior )(?<!related )(?<!compared )\b(?:in order to|to)\s+(?P<goal>(?:adjust|learn|enable|allow|reduce|minimize|maximize|compute|approximate|regulate|control|update|improve|prevent|model|map|train|classify|predict|represent|determine|measure|capture|handle|achieve|solve|maintain|stabilize|optimize)[a-z]*\b[^.;,]{6,110})", re.IGNORECASE)
        colon_pattern = re.compile(
            r"^(?P<subj>[A-Za-z0-9][A-Za-z0-9\s\-(),/]{2,45}?):\s+(?P<pred>[^.;]{12,160})$"
        )

        for unit, is_current_page in unit_items:
            matched = False

            m = purpose_pattern.match(unit)
            if m:
                subj = m.group("subj").strip(" -:;,")
                verb = m.group("verb").lower()
                pred_raw = m.group("pred").strip()
                concept_k = subj.lower()
                if 1 <= len(subj.split()) <= 7 and len(pred_raw) >= 10:
                    matched = True
                    # Extract HOW ("by ...") and WHY ("to ...") clauses when present
                    mech_m = by_mechanism_rx.search(pred_raw)
                    goal_m = to_purpose_rx.search(pred_raw)

                    # 1. CONCEPTUAL: How / Why / Removal / Cause-Effect
                    if mech_m:
                        how_ans = cls._format_sentence_option(f"By {mech_m.group('mech').strip()}")
                        action_part = pred_raw[: mech_m.start()].strip(" ,")
                        base_v = cls._base_verb(verb)
                        action_phrase = f"{base_v} {action_part}".strip()
                        q_how = f"How does {subj} {action_phrase} according to the document?"
                        why_exp = f"{subj} achieves this by {mech_m.group('mech').strip()}, as explained in {doc_context.location_label}: \"{unit}\""
                        candidates.append(("CONCEPTUAL", q_how, how_ans, concept_k, unit, False, "statement", is_current_page, why_exp))

                    if goal_m or verb in {"is used to", "is used for", "helps", "enables", "allows"}:
                        goal_txt = goal_m.group("goal").strip() if goal_m else pred_raw
                        why_ans = cls._format_sentence_option(f"To {goal_txt}" if not goal_txt.lower().startswith("to ") else goal_txt)
                        q_why = f"Why is {subj} used in the described process?"
                        why_exp = f"{subj} is used to {goal_txt.lstrip('to ')}, helping the system operate as described in {doc_context.location_label}: \"{unit}\""
                        candidates.append(("CONCEPTUAL", q_why, why_ans, concept_k, unit, False, "statement", is_current_page, why_exp))

                        # Consequence of removing X
                        rem_ans = cls._format_sentence_option(f"The system could no longer {goal_txt.lstrip('to ').strip()}")
                        q_rem = f"What would most likely happen if {subj} were removed or omitted?"
                        rem_exp = f"Because {subj} is responsible for enabling the system to {goal_txt.lstrip('to ').strip()}, removing it disrupts that capability ({doc_context.location_label}: \"{unit}\")."
                        candidates.append(("CONCEPTUAL", q_rem, rem_ans, concept_k, unit, False, "removal", is_current_page, rem_exp))

                    elif verb in {"causes", "leads to", "results in", "increases", "decreases", "reduces", "improves", "prevents", "affects", "determines"}:
                        eff_ans = cls._format_sentence_option(f"It {verb} {pred_raw}")
                        q_eff = f"How does {subj} affect the system according to the material?"
                        eff_exp = f"According to {doc_context.location_label}, {subj} {verb} {pred_raw}."
                        candidates.append(("CONCEPTUAL", q_eff, eff_ans, concept_k, unit, False, "statement", is_current_page, eff_exp))

                    else:
                        role_ans = cls._format_sentence_option(f"It {verb} {pred_raw}")
                        q_role = f"What is the main purpose or mechanism of {subj}?"
                        role_exp = f"The material explains that {subj} {verb} {pred_raw} ({doc_context.location_label})."
                        candidates.append(("CONCEPTUAL", q_role, role_ans, concept_k, unit, False, "statement", is_current_page, role_exp))

                    # 2. APPLICATION: Scenario / What-if / Which situation demonstrates / Appropriate approach
                    app_behavior = cls._format_sentence_option(f"It {verb} {pred_raw}")
                    q_app_if = (
                        f"If input conditions or error signals change in the system, "
                        f"what role does {subj} play based on the document?"
                    )
                    app_exp = f"In that scenario, {subj} {verb} {pred_raw}, which directly applies the mechanism explained in {doc_context.location_label}."
                    candidates.append(("APPLICATION", q_app_if, app_behavior, concept_k, unit, False, "statement", is_current_page, app_exp))

                    q_app_sit = f"Which behavior best demonstrates {subj} in practice according to the studied material?"
                    candidates.append(("APPLICATION", q_app_sit, app_behavior, concept_k, unit, False, "statement", is_current_page, app_exp))

                    # 3. RECALL: Direct statement / fact
                    rec_body = pred_raw if verb in {"is used to", "is used for", "causes", "leads to", "results in"} else f"It {verb} {pred_raw}"
                    rec_ans = cls._format_sentence_option(rec_body)
                    q_rec = f"According to the document, what does {subj} do?"
                    rec_exp = f"From {doc_context.location_label}: \"{unit}\""
                    candidates.append(("RECALL", q_rec, rec_ans, concept_k, unit, False, "statement", is_current_page, rec_exp))

            if not matched:
                m = def_pattern.match(unit)
                if m:
                    subj = m.group("subj").strip(" -:;,")
                    verb = m.group("verb").lower()
                    raw_pred = m.group("pred").strip()
                    pred = cls._format_sentence_option(raw_pred if raw_pred.lower().startswith(("it ", "the ", "a ", "an ")) else raw_pred)
                    concept_k = subj.lower()
                    if 1 <= len(subj.split()) <= 7 and len(pred) >= 18:
                        matched = True

                        # RECALL
                        if verb == "measures":
                            q_rec = f"According to the document, what does {subj} measure?"
                            rec_ans = cls._format_sentence_option(f"It measures {raw_pred}")
                        elif verb in {"means", "refers to", "denotes"}:
                            q_rec = f"According to the document, what does {subj} refer to?"
                            rec_ans = cls._format_sentence_option(f"It refers to {raw_pred}")
                        else:
                            q_rec = f"Which statement accurately defines {subj}?"
                            rec_ans = cls._format_sentence_option(f"It {verb} {raw_pred}")
                        rec_exp = f"From {doc_context.location_label}: \"{unit}\""
                        candidates.append(("RECALL", q_rec, rec_ans, concept_k, unit, False, "statement", is_current_page, rec_exp))

                        # CONCEPTUAL
                        q_conc = f"Why is {subj} relevant in the context described by the document?"
                        conc_ans = cls._format_sentence_option(f"It represents {raw_pred}")
                        conc_exp = f"Understanding {subj} matters because it {verb} {raw_pred} ({doc_context.location_label})."
                        candidates.append(("CONCEPTUAL", q_conc, conc_ans, concept_k, unit, False, "statement", is_current_page, conc_exp))

                        # APPLICATION
                        q_app = f"Which scenario best demonstrates the concept of {subj} as described in the material?"
                        app_ans = cls._format_sentence_option(f"A case exhibiting {raw_pred}" if len(raw_pred.split()) <= 12 else f"It {verb} {raw_pred}")
                        app_exp = f"This scenario directly reflects how {subj} {verb} {raw_pred} ({doc_context.location_label})."
                        candidates.append(("APPLICATION", q_app, app_ans, concept_k, unit, False, "statement", is_current_page, app_exp))

            if not matched:
                m = colon_pattern.match(unit)
                if m:
                    subj = m.group("subj").strip(" -:;,")
                    raw_pred = m.group("pred").strip()
                    pred = cls._format_sentence_option(raw_pred)
                    concept_k = subj.lower()
                    if 1 <= len(subj.split()) <= 6 and not concept_k.startswith(("page", "slide", "section", "note", "unit", "chapter")):
                        matched = True
                        q_rec = f"Which statement correctly describes {subj}?"
                        q_conc = f"What is the core idea behind {subj} according to the material?"
                        q_app = f"Given a situation involving {subj}, which description aligns with the document?"
                        exp = f"As explained in {doc_context.location_label}, {subj} involves {raw_pred}."
                        candidates.append(("RECALL", q_rec, pred, concept_k, unit, False, "statement", is_current_page, exp))
                        candidates.append(("CONCEPTUAL", q_conc, pred, concept_k, unit, False, "statement", is_current_page, exp))
                        candidates.append(("APPLICATION", q_app, pred, concept_k, unit, False, "statement", is_current_page, exp))

            # Concept / technique identification (RECALL / APPLICATION)
            for term in doc_terms:
                term_rx = re.compile(rf"\b{re.escape(term)}\b", re.IGNORECASE)
                m_term = term_rx.search(unit)
                if m_term and len(unit.split()) >= 6:
                    before = unit[: m_term.start()].rstrip().lower()
                    prev_word = before.split()[-1] if before.split() else ""
                    if prev_word and prev_word not in {"the", "a", "an", "of", "in", "to", "for", "with", "by", "on", "using", "via", "called"}:
                        continue
                    masked = term_rx.sub("this concept", unit, count=1).strip()
                    if (
                        len(masked) >= 25
                        and term.lower() not in masked.lower()
                        and not masked.lower().startswith("this concept ")
                        and not re.match(r"^(page|slide)\s+\d+\b", masked.lower())
                    ):
                        q_rec = f"Which concept or technique mentioned in the material is described as: \"{cls._truncate(masked, 115)}\"?"
                        q_app = f"Given a situation requiring the behavior \"{cls._truncate(masked, 100)}\", which approach from the document applies?"
                        exp = f"{term} matches this behavior directly from {doc_context.location_label}: \"{unit}\""
                        candidates.append(("RECALL", q_rec, term, term.lower(), unit, True, "term", is_current_page, exp))
                        candidates.append(("APPLICATION", q_app, term, term.lower(), unit, True, "term", is_current_page, exp))
                        break

            # General grounded statement fallback if line wasn't matched by structured patterns
            if not matched and 6 <= len(unit.split()) <= 28:
                clean_stmt = cls._format_sentence_option(unit)
                topic_hint = cls._pick_topic_hint(unit, doc_terms)
                c_key = topic_hint.lower() if topic_hint else clean_stmt.lower()[:40]
                if topic_hint:
                    q_rec = f"Which of the following is stated in the document regarding {topic_hint}?"
                    q_conc = f"According to the material, how does {topic_hint} function or apply?"
                else:
                    q_rec = "Which of the following statements is supported by the studied material?"
                    q_conc = "Which conceptual relationship is supported by the studied material?"
                exp = f"Supported by {doc_context.location_label}: \"{unit}\""
                candidates.append(("RECALL", q_rec, clean_stmt, c_key, unit, False, "statement", is_current_page, exp))
                candidates.append(("CONCEPTUAL", q_conc, clean_stmt, c_key, unit, False, "statement", is_current_page, exp))

        if not candidates:
            logger.info("Question validation: FAILED - No candidate questions could be formed from context.")
            return None

        # Try target_type first, then fallback order preferring understanding over rote recall
        type_order = [target_type] + [t for t in ("CONCEPTUAL", "APPLICATION", "RECALL") if t != target_type]

        for active_type in type_order:
            typed_pool = [c for c in candidates if c[0] == active_type]
            if not typed_pool:
                continue

            random.shuffle(typed_pool)
            # Prioritize: (1) currently viewed page, (2) concept not yet tested with this angle,
            # (3) specific why/how/if/scenario phrasing over generic fallback phrasing
            typed_pool.sort(
                key=lambda c: (
                    0 if c[7] else 1,
                    1 if active_type in tested_map.get(c[3], []) else 0,
                    1 if (c[1].startswith("Which of the following") or c[1].startswith("What is the main purpose")) else 0,
                )
            )

            logger.info("Question type: %s", active_type)

            for q_type, q_text, correct_opt, concept_key, src_unit, is_term, d_mode, _, why_exp in typed_pool:
                logger.info("Candidate question generated: %s", q_text)

                if active_type in tested_map.get(concept_key, []):
                    logger.info("Question validation: FAILED - Concept '%s' already tested via %s.", concept_key, active_type)
                    continue

                if is_question_duplicate(q_text, previous_questions):
                    logger.info("Question validation: FAILED - Duplicate or closely paraphrased question.")
                    continue

                distractors = cls._build_distractors(
                    question_text=q_text,
                    correct_opt=correct_opt,
                    subj_key=concept_key,
                    is_term=is_term,
                    domain_key=domain_key,
                    doc_context_text=doc_context.text,
                    doc_terms=doc_terms,
                    distractor_mode=d_mode,
                )
                if len(distractors) < 3:
                    logger.info("Question validation: FAILED - Could not build 3 distinct plausible distractors.")
                    continue

                options = [correct_opt] + distractors[:3]
                random.shuffle(options)
                correct_idx = options.index(correct_opt)

                quiz_q = QuizQuestion(
                    question=q_text,
                    options=options,
                    correct_index=correct_idx,
                    explanation=why_exp,
                    source_doc_name=doc_context.document_name,
                    source_location=doc_context.location_label,
                    question_type=q_type,
                    concept_key=concept_key,
                )

                ok, reason = cls.validate_question(quiz_q, doc_context, previous_questions)
                if ok:
                    logger.info("Correct answer grounded in document: %s", correct_opt)
                    logger.info("Distractors generated: 3")
                    logger.info("Question validation: PASSED")
                    return quiz_q
                logger.info("Question validation: FAILED - %s", reason)

        return None

    _REMOVAL_MISCONCEPTIONS = [
        "The system would immediately achieve zero error using fixed default parameters.",
        "All remaining components would automatically compensate with identical accuracy.",
        "The process would continue adapting identically without needing any feedback.",
        "Output accuracy would improve because fewer parameters need adjustment.",
        "The model would permanently lock all inputs to a single constant output value.",
    ]

    # Targeted conceptual distractor sets keyed by concept keywords (clean standalone sentences)
    _TOPIC_DISTRACTORS: List[Tuple[set[str], List[str]]] = [
        (
            {"minimum", "smallest", "min"},
            [
                "It selects the largest value from the given inputs.",
                "It calculates the average value of the inputs.",
                "It calculates the difference between the input values.",
                "It computes the cumulative sum across all input values.",
            ],
        ),
        (
            {"maximum", "largest", "max"},
            [
                "It selects the smallest value from the given inputs.",
                "It calculates the average value of the inputs.",
                "It calculates the difference between the input values.",
                "It replaces all positive inputs with zero.",
            ],
        ),
        (
            {"average", "mean"},
            [
                "It selects the smallest value from the given inputs.",
                "It selects the largest value from the given inputs.",
                "It multiplies every input value together without scaling.",
                "It keeps only the first input value and discards the rest.",
            ],
        ),
        (
            {"backpropagation", "gradient", "weights", "weight", "learning"},
            [
                "It freezes all weights at their initial values and adjusts only the input labels.",
                "It passes input values forward without using prediction error to update weights.",
                "It updates weights randomly without measuring how error changes across layers.",
                "It removes hidden layers so outputs depend only on fixed constant biases.",
            ],
        ),
        (
            {"activation", "sigmoid", "tanh", "relu", "threshold", "nonlinear", "nonlinearity"},
            [
                "It keeps every neuron strictly linear so outputs scale proportionally without bounds.",
                "It locks all neuron outputs to a single constant value regardless of inputs.",
                "It discards weighted sums and forwards unscaled raw inputs directly.",
                "It resets all connection weights to zero after each forward pass.",
            ],
        ),
        (
            {"bias"},
            [
                "It forces every decision boundary to pass strictly through the origin.",
                "It locks all neuron weights permanently before training begins.",
                "It replaces the activation function with an unscaled sum of inputs.",
                "It discards output error signals during iterative training updates.",
            ],
        ),
        (
            {"feedback", "control", "controller", "pid", "plant", "adaptive", "sensor"},
            [
                "It operates in open-loop mode without measuring actual system outputs.",
                "It keeps controller parameters fixed regardless of changes in plant dynamics.",
                "It ignores deviations between the target setpoint and measured output.",
                "It discards sensor measurements immediately after system initialization.",
            ],
        ),
        (
            {"radial", "rbf", "basis"},
            [
                "It relies exclusively on global linear hyperplanes across the entire input space.",
                "It eliminates hidden units and maps inputs using static lookup tables.",
                "It freezes center locations and widths at zero throughout training.",
                "It replaces local distance computations with fixed constant outputs.",
            ],
        ),
    ]

    @classmethod
    def _build_distractors(
        cls,
        question_text: str,
        correct_opt: str,
        subj_key: str,
        is_term: bool,
        domain_key: str,
        doc_context_text: str,
        doc_terms: List[str],
        distractor_mode: str = "statement",
    ) -> List[str]:
        distractors: List[str] = []
        seen_opts = {correct_opt.lower()}
        correct_tokens = _content_tokens(correct_opt)
        doc_lower = doc_context_text.lower()
        domain_spec = cls._DOMAIN_CATALOG.get(domain_key, cls._DOMAIN_CATALOG["general_stem"])

        def _is_valid_distractor(cand: str, must_not_appear_in_doc: bool = False, allow_term: bool = False) -> bool:
            c_clean = cls._format_option(cand) if allow_term else cls._format_sentence_option(cand)
            c_ok, _ = cls._is_clean_option(c_clean, allow_short_term=allow_term)
            if not c_ok:
                return False
            c_low = c_clean.lower()
            if c_low in seen_opts:
                return False
            if subj_key and len(subj_key) >= 4 and subj_key in c_low and not allow_term:
                return False
            c_tokens = _content_tokens(c_clean)
            if correct_tokens and c_tokens:
                overlap = len(correct_tokens & c_tokens) / float(max(1, min(len(correct_tokens), len(c_tokens))))
                if overlap >= 0.65:
                    return False
            if must_not_appear_in_doc and c_low.rstrip(".") in doc_lower:
                return False
            return True

        def _add_from_pool(pool: List[str], must_not_appear_in_doc: bool = True, allow_term: bool = False) -> bool:
            items = list(pool)
            random.shuffle(items)
            for item in items:
                if _is_valid_distractor(item, must_not_appear_in_doc=must_not_appear_in_doc, allow_term=allow_term):
                    fmt = cls._format_option(item) if allow_term else cls._format_sentence_option(item)
                    seen_opts.add(fmt.lower())
                    distractors.append(fmt)
                if len(distractors) == 3:
                    return True
            return False

        if distractor_mode == "removal":
            _add_from_pool(cls._REMOVAL_MISCONCEPTIONS, must_not_appear_in_doc=True)
            return distractors

        if is_term:
            clean_doc_terms = [
                t for t in doc_terms
                if t.lower() != correct_opt.lower() and cls._is_clean_option(t, allow_short_term=True)[0]
            ]
            if _add_from_pool(clean_doc_terms, must_not_appear_in_doc=False, allow_term=True):
                return distractors
            domain_terms = list(domain_spec["terms"]) + list(cls._DOMAIN_CATALOG["general_stem"]["terms"])
            _add_from_pool(domain_terms, must_not_appear_in_doc=True, allow_term=True)
            return distractors

        # 1. Check for topic-targeted conceptual distractors directly related to the question
        q_and_ans_words = set(re.findall(r"[a-z]+", f"{question_text} {subj_key} {correct_opt}".lower()))
        for trigger_words, topic_pool in cls._TOPIC_DISTRACTORS:
            if q_and_ans_words & trigger_words:
                if _add_from_pool(topic_pool, must_not_appear_in_doc=True):
                    return distractors

        # 2. Match phrasing style ("By ...", "To ...") when applicable
        lower_c = correct_opt.lower()
        if lower_c.startswith("by "):
            if _add_from_pool(
                [
                    "By keeping all parameters fixed at their initial values throughout execution.",
                    "By discarding output error measurements before updating any system states.",
                    "By replacing adaptive computations with uncoupled random guesses.",
                    "By ignoring input variations once the initial output has been produced.",
                ],
                must_not_appear_in_doc=True,
            ):
                return distractors

        if lower_c.startswith("to "):
            if _add_from_pool(
                [
                    "To freeze system parameters permanently before observing any output error.",
                    "To eliminate all intermediate representations and rely on static lookup values.",
                    "To bypass feedback comparisons so inputs pass through unmodified.",
                    "To prevent the model from updating when operating conditions change.",
                ],
                must_not_appear_in_doc=True,
            ):
                return distractors

        # 3. Clean domain-aligned standalone conceptual misunderstandings (never raw PDF fragments)
        domain_stmts = [f"It {s[0].lower() + s[1:]}" for s in domain_spec["statements"]]
        general_stmts = [f"It {s[0].lower() + s[1:]}" for s in cls._DOMAIN_CATALOG["general_stem"]["statements"]]
        _add_from_pool(domain_stmts + general_stmts, must_not_appear_in_doc=True)
        return distractors

    @classmethod
    def _extract_informative_units_with_priority(cls, text: str) -> List[Tuple[str, bool]]:
        """
        Returns [(unit, is_current_page), ...] preserving current-page priority.
        """
        current_chunks: List[str] = []
        other_chunks: List[str] = []
        in_current = False

        for line in (text or "").splitlines():
            stripped = line.strip()
            if re.match(r"^\[(Page|Slide)\s+\d+.*\]$", stripped, re.IGNORECASE):
                in_current = "(Currently Viewing)" in stripped
                continue
            if in_current:
                current_chunks.append(line)
            else:
                other_chunks.append(line)

        results: List[Tuple[str, bool]] = []
        seen = set()
        for unit in cls._extract_informative_units("\n".join(current_chunks)):
            if unit.lower() not in seen:
                seen.add(unit.lower())
                results.append((unit, True))
        for unit in cls._extract_informative_units("\n".join(other_chunks)):
            if unit.lower() not in seen:
                seen.add(unit.lower())
                results.append((unit, False))
        return results

    @staticmethod
    def _extract_domain_terms(text: str) -> List[str]:
        """Extracts multi-word concept phrases or uppercase technical acronyms from the document."""
        multi_word = re.findall(r"\b([A-Z][a-zA-Z0-9\-]+(?:\s+[A-Z][a-zA-Z0-9\-]+){1,3})\b", text or "")
        acronyms = re.findall(r"\b([A-Z]{2,6})\b", text or "")
        ignored = {
            "Page", "Slide", "Section", "Unit", "Chapter", "Currently", "Viewing",
            "Figure", "Table", "Example", "Note", "Introduction", "Overview", "Summary",
            "The", "This", "These", "Those", "When", "Where", "Which", "What", "However",
            "PDF", "DOCX", "PPTX", "URL", "HTTP", "HTTPS",
        }
        terms: List[str] = []
        seen = set()
        for m in multi_word + acronyms:
            clean = m.strip()
            if len(clean) < 3 or clean in ignored or clean.split()[0] in ignored:
                continue
            if clean.lower() not in seen:
                seen.add(clean.lower())
                terms.append(clean)
        return terms[:25]

    @staticmethod
    def _pick_topic_hint(unit: str, doc_terms: List[str]) -> str:
        unit_low = unit.lower()
        for term in doc_terms:
            if term.lower() in unit_low:
                return term
        skip_words = _STOPWORDS | {
            "artificial", "basic", "general", "simple", "common", "using", "each",
            "first", "second", "third", "many", "some", "other", "several", "various",
            "main", "major", "minor", "good", "better", "best", "high", "higher", "low",
        }
        words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]{3,}", unit) if w.lower() not in skip_words]
        return words[0] if words else ""

    @staticmethod
    def _truncate(text: str, limit: int) -> str:
        if len(text) <= limit:
            return text
        return text[: limit - 3].rsplit(" ", 1)[0] + "..."

    @classmethod
    def _extract_informative_units(cls, text: str) -> List[str]:
        """
        Extracts clean, complete readable statements from prose and slide PDFs,
        discarding exercise prompts, stray headings, artifacts, and broken fragments.
        """
        raw_lines: List[str] = []
        for line in text.splitlines():
            stripped = _ARTIFACT_CHARS_RX.sub(" ", line).strip()
            stripped = re.sub(r"[ \t]+", " ", stripped).strip()
            if not stripped:
                continue
            if re.match(r"^\[(Page|Slide)\s+\d+.*\]$", stripped, re.IGNORECASE):
                continue
            if re.match(r"^(?:page|slide)\s+\d+\b", stripped, re.IGNORECASE):
                continue
            if re.fullmatch(r"\d+(\s*/\s*\d+)?", stripped):
                continue
            if re.match(r"^(unit|chapter|module|lecture|agenda|course overview|learning objectives)\b", stripped, re.IGNORECASE):
                continue
            if _EXERCISE_LINE_RX.match(stripped):
                continue
            if stripped.endswith(":"):
                # Standalone heading label (e.g. "Minimum:" or "Backpropagation:")
                continue
            stripped = re.sub(r"^(?:[\-\*\+]+|o(?=\s+[A-Z])|\(\d+\))\s+", "", stripped).strip()
            if stripped:
                raw_lines.append(stripped)

        # Merge PDF line-wrapped sentences cleanly when a line ends mid-sentence
        merged_lines: List[str] = []
        for line in raw_lines:
            if (
                merged_lines
                and not merged_lines[-1].endswith((".", "!", "?", ":"))
                and line[0].islower()
            ):
                merged_lines[-1] = f"{merged_lines[-1]} {line}"
            else:
                merged_lines.append(line)

        candidates: List[str] = []
        for line in merged_lines:
            parts = re.split(r"(?<=[.!?])\s+", line)
            for part in parts:
                candidates.append(part)

        units: List[str] = []
        seen = set()
        for part in candidates:
            s = re.sub(r"\s+", " ", part).strip().rstrip(".")
            word_count = len(s.split())
            if word_count < 6 or word_count > 42:
                continue
            ok, _ = cls._is_clean_text_fragment(s)
            if not ok:
                continue
            if s.lower() not in seen:
                seen.add(s.lower())
                units.append(s)
        return units

    @staticmethod
    def _base_verb(verb: str) -> str:
        """Converts third-person singular verb to infinitive form after 'does'."""
        v = (verb or "").strip().lower()
        if v.endswith("s") and len(v) > 3 and not v.endswith("ss"):
            return v[:-1]
        return v

    @staticmethod
    def _format_option(text: str) -> str:
        opt = _ARTIFACT_CHARS_RX.sub(" ", (text or ""))
        opt = re.sub(r"\s+", " ", opt).strip().strip(" .,;:")
        if len(opt) > 130:
            opt = opt[:127].rsplit(" ", 1)[0] + "..."
        if opt:
            opt = opt[0].upper() + opt[1:]
        return opt

    @classmethod
    def _format_sentence_option(cls, text: str) -> str:
        opt = cls._format_option(text)
        if opt and not opt.endswith((".", "!", "?", "...")):
            opt += "."
        return opt


class AnswerValidator:
    """Validates a selected option against the generated QuizQuestion."""

    @staticmethod
    def validate(question: QuizQuestion, selected_index: int) -> QuizResult:
        is_correct = (
            isinstance(selected_index, int)
            and 0 <= selected_index < len(question.options)
            and selected_index == question.correct_index
        )
        correct_opt = (
            question.options[question.correct_index]
            if 0 <= question.correct_index < len(question.options)
            else ""
        )
        return QuizResult(
            selected_index=selected_index,
            is_correct=is_correct,
            correct_index=question.correct_index,
            correct_option=correct_opt,
            explanation=question.explanation,
        )


class QuizGenerationWorker(QThread):
    """Background worker to generate a quiz question without blocking the UI thread."""

    quiz_ready = Signal(object)   # QuizQuestion
    quiz_skipped = Signal(str)    # reason

    def __init__(
        self,
        doc_context: DocumentContext,
        previous_questions: List[str],
        target_type: Optional[str] = None,
        tested_concepts: Optional[Dict[str, List[str]]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.doc_context = doc_context
        self.previous_questions = list(previous_questions)
        self.target_type = target_type
        self.tested_concepts = dict(tested_concepts or {})

    def run(self):
        try:
            question = QuestionGenerator.generate(
                self.doc_context,
                self.previous_questions,
                target_type=self.target_type,
                tested_concepts=self.tested_concepts,
            )
            if question is not None:
                self.quiz_ready.emit(question)
            else:
                self.quiz_skipped.emit("No suitable non-repeated question could be generated.")
        except Exception as e:
            logger.warning("Quiz generation failed cleanly: %s", e)
            self.quiz_skipped.emit(str(e))
