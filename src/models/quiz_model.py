"""
Data Models for LockIn Context-Aware Pop-Up Quiz feature.
"""

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class QuizQuestion:
    question: str
    options: List[str]
    correct_index: int
    explanation: str
    source_doc_name: str = ""
    source_location: str = ""
    question_type: str = "CONCEPTUAL"   # RECALL | CONCEPTUAL | APPLICATION
    concept_key: str = ""


@dataclass
class QuizResult:
    selected_index: int
    is_correct: bool
    correct_index: int
    correct_option: str
    explanation: str


@dataclass
class QuizSessionStats:
    total_asked: int = 0
    correct_count: int = 0
    incorrect_count: int = 0
    skipped_count: int = 0
    asked_questions: List[str] = field(default_factory=list)
    asked_types: List[str] = field(default_factory=list)
    tested_concepts: Dict[str, List[str]] = field(default_factory=dict)

    def record_question_seen(
        self,
        question_text: str,
        max_history: int = 25,
        question_type: str = "",
        concept_key: str = "",
    ):
        cleaned = (question_text or "").strip()
        if cleaned and cleaned not in self.asked_questions:
            self.asked_questions.append(cleaned)
            if len(self.asked_questions) > max_history:
                self.asked_questions = self.asked_questions[-max_history:]
        if question_type:
            self.asked_types.append(question_type.upper())
        c_key = (concept_key or "").strip().lower()
        if c_key:
            angles = self.tested_concepts.setdefault(c_key, [])
            q_type = (question_type or "CONCEPTUAL").upper()
            if q_type not in angles:
                angles.append(q_type)

    def record_answer(
        self,
        is_correct: bool,
        question_text: str,
        max_history: int = 25,
        question_type: str = "",
        concept_key: str = "",
    ):
        self.total_asked += 1
        if is_correct:
            self.correct_count += 1
        else:
            self.incorrect_count += 1
        self.record_question_seen(
            question_text,
            max_history=max_history,
            question_type=question_type,
            concept_key=concept_key,
        )

    def record_skip(
        self,
        question_text: str,
        max_history: int = 25,
        question_type: str = "",
        concept_key: str = "",
    ):
        self.skipped_count += 1
        self.record_question_seen(
            question_text,
            max_history=max_history,
            question_type=question_type,
            concept_key=concept_key,
        )

    def reset(self):
        self.total_asked = 0
        self.correct_count = 0
        self.incorrect_count = 0
        self.skipped_count = 0
        self.asked_questions.clear()
        self.asked_types.clear()
        self.tested_concepts.clear()
