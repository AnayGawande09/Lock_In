"""
End-to-end verification tests for LockIn existing flows and the
Context-Aware Pop-Up Quiz feature.
"""

import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

# Ensure Lockin/ is on sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainter, QPageSize, QPdfWriter
from PySide6.QtWidgets import QApplication, QDialog

from src import config
from src.models.quiz_model import QuizQuestion, QuizSessionStats
from src.models.timer_model import TimerState
from src.services.file_service import FileService
from src.services.quiz_manager import QuizManager
from src.services.quiz_service import (
    AnswerValidator,
    DocumentContext,
    DocumentContextProvider,
    QuestionGenerator,
    is_question_duplicate,
)
from src.styles.theme_manager import ThemeManager
from src.views.components.quiz_popup import QuizPopup
from src.views.main_window import MainWindow


APP = QApplication.instance() or QApplication(sys.argv)

# Starting a focus session engages real OS-level restrictions (taskbar hide,
# keyboard hook, hosts-file edits) and writes a DB row. Stub those out so the
# tests exercise the UI/quiz flow without touching the machine.
from src.services.block_service import BlockService
from src.services.lock_service import WindowsLockService
from src.services.storage_service import StorageService

for _target, _name in (
    (WindowsLockService, "engage_lock"),
    (WindowsLockService, "release_lock"),
    (BlockService, "engage_blocking"),
    (BlockService, "release_blocking"),
    (StorageService, "start_session_record"),
    (StorageService, "complete_session_record"),
):
    patch.object(_target, _name, return_value=None).start()

# A locked session blocks window close with a modal warning; never block on it here.
patch("PySide6.QtWidgets.QMessageBox.warning", return_value=None).start()


def _close_window(window):
    """Release the (stubbed) session lock so closeEvent doesn't veto the close."""
    window.focus_session_screen._locked_active = False
    window.close()


def _create_sample_pdf(path: Path, page_texts: list[str]):
    """Builds a minimal standard PDF 1.4 file with extractable Helvetica text per page."""
    n = len(page_texts)
    page_obj_ids = [3 + i * 2 for i in range(n)]
    font_obj_id = 3 + n * 2

    objs: list[str] = [
        "1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        f"2 0 obj << /Type /Pages /Kids [{' '.join(f'{pid} 0 R' for pid in page_obj_ids)}] /Count {n} >> endobj\n",
    ]
    for i, text in enumerate(page_texts):
        pid = page_obj_ids[i]
        cid = pid + 1
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET"
        objs.append(
            f"{pid} 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {cid} 0 R /Resources << /Font << /F1 {font_obj_id} 0 R >> >> >> endobj\n"
        )
        objs.append(
            f"{cid} 0 obj << /Length {len(stream.encode('latin-1'))} >> stream\n{stream}\nendstream endobj\n"
        )
    objs.append(f"{font_obj_id} 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n")

    buf = b"%PDF-1.4\n"
    offsets: list[int] = []
    for obj in objs:
        offsets.append(len(buf))
        buf += obj.encode("latin-1")
    xref_pos = len(buf)
    buf += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1")
    for off in offsets:
        buf += f"{off:010d} 00000 n \n".encode("latin-1")
    buf += (
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF"
    ).encode("latin-1")
    path.write_bytes(buf)


def _create_sample_docx(path: Path, paragraphs: list[str]):
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", xml)


def _create_sample_pptx(path: Path, slides: list[str]):
    with zipfile.ZipFile(path, "w") as zf:
        for idx, text in enumerate(slides, start=1):
            xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                f"<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>{text}</a:t></a:r></a:p>"
                "</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
            )
            zf.writestr(f"ppt/slides/slide{idx}.xml", xml)


class TestLockInQuizFeature(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_existing_navigation_and_theme_preserved(self):
        window = MainWindow()
        self.assertEqual(window.stacked_widget.currentIndex(), 0)

        window.navigate_to_session_setup(1800)
        self.assertEqual(window.stacked_widget.currentIndex(), 1)

        md_path = self.tmp_path / "notes.md"
        md_path.write_text(
            "# Microeconomics\n\n"
            "Price elasticity of demand measures the responsiveness of quantity demanded to a change in price.\n"
            "Inelastic demand refers to situations where quantity demanded responds very little to price changes.\n"
            "Cross-price elasticity measures how demand for one good responds to price changes of another good.\n"
            "Consumer surplus represents the difference between willingness to pay and actual market price.\n",
            encoding="utf-8",
        )
        doc = FileService.create_document_item(str(md_path))
        self.assertIsNotNone(doc)

        window.navigate_to_focus_session(1800, [doc])
        self.assertEqual(window.stacked_widget.currentIndex(), 2)
        self.assertEqual(window.focus_session_screen.active_document.name, "notes.md")
        self.assertEqual(window.focus_session_screen.timer_model.state, TimerState.RUNNING)

        # Toggle Light / Dark theme cleanly
        ThemeManager.instance().set_theme("light")
        self.assertEqual(ThemeManager.instance().current_theme, "light")
        ThemeManager.instance().set_theme("dark")
        self.assertEqual(ThemeManager.instance().current_theme, "dark")

        window.focus_session_screen.quiz_manager.stop_session()
        window.focus_session_screen.timer_model.stop()
        window.navigate_to_welcome()
        self.assertEqual(window.stacked_widget.currentIndex(), 0)
        _close_window(window)

    def test_pdf_docx_pptx_and_fallback_extraction(self):
        # 1. Real multi-page PDF with page-level prioritization (page 12 -> pages 10-14)
        pdf_path = self.tmp_path / "Advanced_Microeconomics.pdf"
        pages = [
            f"Page {i} topic overview. Marginal utility measures additional satisfaction from consuming one more unit."
            for i in range(1, 16)
        ]
        pages[11] = (
            "Price elasticity of demand measures the responsiveness of quantity demanded to a change in price. "
            "Income elasticity refers to how quantity demanded responds to changes in consumer income."
        )
        _create_sample_pdf(pdf_path, pages)

        window = MainWindow()
        doc_pdf = FileService.create_document_item(str(pdf_path))
        window.navigate_to_focus_session(3600, [doc_pdf])
        APP.processEvents()

        # Jump PDF viewer to page 12 (0-indexed 11)
        pdf_viewer = window.focus_session_screen.doc_workspace.pdf_viewer
        self.assertEqual(pdf_viewer.total_pages, 15)
        pdf_viewer.page_navigator.jump(11, QPointF(), 1.0)
        APP.processEvents()

        ctx = window.focus_session_screen.quiz_manager._context_provider.get_context()
        self.assertIsNotNone(ctx)
        self.assertEqual(ctx.document_name, "Advanced_Microeconomics.pdf")
        self.assertIn("Page 12 (Currently Viewing)", ctx.text)
        self.assertIn("Price elasticity of demand", ctx.text)

        window.focus_session_screen.quiz_manager.stop_session()
        window.focus_session_screen.timer_model.stop()
        _close_window(window)

        # 2. DOCX extraction
        docx_path = self.tmp_path / "Lecture.docx"
        _create_sample_docx(
            docx_path,
            [
                "Supply elasticity measures how quantity supplied responds to price changes.",
                "Equilibrium price refers to the market price where quantity supplied equals quantity demanded.",
            ],
        )
        self.assertIn("Supply elasticity", FileService.extract_docx_text(str(docx_path)))

        # 3. PPTX extraction
        pptx_path = self.tmp_path / "Slides.pptx"
        _create_sample_pptx(pptx_path, ["Slide One: Opportunity cost", "Slide Two: Comparative advantage"])
        slides_out = FileService.extract_pptx_slides(str(pptx_path))
        self.assertEqual(len(slides_out), 2)
        self.assertIn("Comparative advantage", slides_out[1])

        # 4. Graceful None on image / empty / corrupted files
        img_path = self.tmp_path / "diagram.png"
        img_path.write_bytes(b"\x89PNG\r\n\x1a\n")
        img_doc = FileService.create_document_item(str(img_path))
        provider = DocumentContextProvider(
            get_active_document=lambda: img_doc,
            get_uploaded_files=lambda: [img_doc],
        )
        self.assertIsNone(provider.get_context())

    def test_question_generation_deduplication_and_validation(self):
        self.assertTrue(
            is_question_duplicate(
                "What does price elasticity measure?",
                ["What does elasticity measure?"],
            )
        )
        self.assertFalse(
            is_question_duplicate(
                "What causes a rightward shift in the supply curve?",
                ["What does price elasticity measure?"],
            )
        )

        ctx = DocumentContext(
            document_name="Microeconomics.md",
            file_type="Text",
            location_label="Document excerpt",
            text=(
                "Price elasticity of demand measures the responsiveness of quantity demanded to a change in price.\n"
                "Income elasticity of demand refers to the sensitivity of demand to changes in consumer income.\n"
                "Consumer surplus represents the gap between willingness to pay and the actual market price paid.\n"
                "Opportunity cost denotes the value of the next best alternative forgone when making a choice.\n"
                "Deadweight loss causes a reduction in total economic welfare due to market inefficiency."
            ),
        )
        with patch("src.services.quiz_service.GeminiService.get_api_key", return_value=""):
            q1 = QuestionGenerator.generate(ctx, [])
            self.assertIsNotNone(q1)
            self.assertEqual(len(q1.options), 4)
            self.assertEqual(len(set(q1.options)), 4)
            self.assertTrue(0 <= q1.correct_index < 4)

            q2 = QuestionGenerator.generate(ctx, [q1.question])
            self.assertIsNotNone(q2)
            self.assertFalse(is_question_duplicate(q2.question, [q1.question]))

        # AnswerValidator verification (correct vs incorrect)
        res_ok = AnswerValidator.validate(q1, q1.correct_index)
        self.assertTrue(res_ok.is_correct)
        wrong_idx = (q1.correct_index + 1) % 4
        res_bad = AnswerValidator.validate(q1, wrong_idx)
        self.assertFalse(res_bad.is_correct)
        self.assertEqual(res_bad.correct_option, q1.options[q1.correct_index])

    def test_quiz_popup_ui_and_score_update(self):
        q = QuizQuestion(
            question="What does price elasticity of demand measure?",
            options=[
                "Change in supply caused by income",
                "Responsiveness of quantity demanded to price changes",
                "Change in production caused by taxes",
                "Relationship between wages and employment",
            ],
            correct_index=1,
            explanation="The document states price elasticity of demand measures responsiveness of quantity demanded to price changes.",
            source_doc_name="Advanced_Microeconomics.pdf",
            source_location="Pages 10–14",
        )
        stats = QuizSessionStats()
        popup = QuizPopup(q, stats, AnswerValidator)
        popup.answer_submitted.connect(
            lambda res: stats.record_answer(res.is_correct, q.question)
        )

        self.assertFalse(popup.submit_btn.isEnabled())
        self.assertTrue(popup.feedback_frame.isHidden())

        # Select wrong option first -> feedback displays Not quite + Correct answer
        popup._on_option_selected(0)
        self.assertTrue(popup.submit_btn.isEnabled())
        popup._submit_answer()

        self.assertTrue(popup.submitted)
        self.assertFalse(popup.feedback_frame.isHidden())
        self.assertEqual(popup.feedback_title.text(), "Not quite")
        self.assertIn("Responsiveness of quantity demanded", popup.feedback_correct_ans.text())
        self.assertEqual(stats.total_asked, 1)
        self.assertEqual(stats.incorrect_count, 1)
        self.assertEqual(popup.score_pill.text(), "Score: 0/1")
        self.assertEqual(popup.submit_btn.text(), "Continue Studying")
        popup.close()

    def test_quiz_manager_timing_safety_and_skip_on_empty(self):
        window = MainWindow()
        # No documents uploaded -> should safely skip without crashing
        window.navigate_to_focus_session(1800, [])
        window.show()
        APP.processEvents()

        qm: QuizManager = window.focus_session_screen.quiz_manager
        # Not yet due at t=10s
        qm.on_timer_tick(10)
        self.assertFalse(qm._quiz_pending)

        # Safe-to-interrupt respects active typing in AI input
        window.focus_session_screen.ai_copilot_widget.input_field.setFocus()
        window.focus_session_screen.ai_copilot_widget.input_field.setText("What is elasticity")
        self.assertFalse(qm.is_safe_to_interrupt())

        window.focus_session_screen.ai_copilot_widget.input_field.clear()
        window.focus_session_screen.doc_workspace.setFocus()
        self.assertTrue(qm.is_safe_to_interrupt())

        # Trigger at interval with no docs -> schedules next cycle cleanly without crash
        old_next = qm._next_quiz_elapsed
        qm.on_timer_tick(old_next)
        self.assertGreater(qm._next_quiz_elapsed, old_next)

        qm.stop_session()
        window.focus_session_screen.timer_model.stop()
        _close_window(window)

    def test_gemini_json_generation_and_light_theme_popup(self):
        ctx = DocumentContext(
            document_name="Macro.pdf",
            file_type="PDF",
            location_label="Pages 10–14",
            text=(
                "Price elasticity of demand measures how strongly quantity demanded responds to a change in price. "
                "When demand is elastic, a small price increase leads to a disproportionately large drop in quantity demanded."
            ),
        )

        class _FakeResp:
            text = (
                '{"skip": false, '
                '"question": "What happens when demand is price elastic and price rises slightly?", '
                '"options": ["Quantity demanded drops disproportionately", "Supply becomes fixed", "Taxes are eliminated", "Income elasticity turns negative"], '
                '"correct_index": 0, '
                '"explanation": "The excerpt notes a small price increase causes a disproportionately large drop in quantity demanded."}'
            )

        class _FakeClient:
            def __init__(self, api_key=None):
                self.models = type("Models", (), {
                    "generate_content": staticmethod(lambda **kw: _FakeResp())
                })()

        with patch("src.services.quiz_service.GeminiService.get_api_key", return_value="test-key"),              patch("google.genai.Client", _FakeClient):
            q = QuestionGenerator.generate(ctx, [])
            self.assertIsNotNone(q)
            self.assertEqual(q.source_doc_name, "Macro.pdf")
            self.assertEqual(q.source_location, "Pages 10–14")
            self.assertIn("Quantity demanded drops disproportionately", q.options)

        ThemeManager.instance().set_theme("light")
        stats = QuizSessionStats()
        popup = QuizPopup(q, stats, AnswerValidator)
        popup.answer_submitted.connect(lambda res: stats.record_answer(res.is_correct, q.question))
        popup._on_option_selected(q.correct_index)
        popup._submit_answer()
        self.assertEqual(popup.feedback_title.text(), "✓  Correct")
        self.assertEqual(stats.correct_count, 1)
        self.assertEqual(popup.score_pill.text(), "Score: 1/1")
        popup.close()
        ThemeManager.instance().set_theme("dark")

    def test_84_page_pdf_progressive_expansion_and_sparse_slide_quiz(self):
        # Model an 84-page Neural Networks for Control PDF where pages 1-3 are brief (~667 chars)
        # and pages 4-6 contain richer content.
        pdf_path = self.tmp_path / "Unit II Neural Networks for Control.pdf"
        pages = [
            "Unit II: Neural Networks for Control Systems. Course Overview and Learning Objectives.",
            "Agenda: Biological neurons, Perceptron model, Activation functions, Backpropagation training.",
            (
                "Artificial neural networks approximate nonlinear control mappings from input-output data. "
                "Feedback control systems use sensor measurements to regulate plant behavior dynamically. "
                "Adaptive controllers adjust parameters online when plant dynamics change over time. "
                "Each neuron computes a weighted sum of inputs followed by a nonlinear activation function."
            ),
            (
                "The Perceptron model updates synaptic weights using supervised error correction rules. "
                "Gradient descent minimizes the squared error between desired and actual plant outputs. "
                "Sigmoid activation maps weighted sums smoothly into the interval between zero and one. "
                "Multilayer perceptrons use hidden layers to represent complex nonlinear control surfaces."
            ),
            (
                "Backpropagation propagates output error gradients backward through hidden layers. "
                "Radial Basis Function networks provide localized approximation for nonlinear control."
            ),
        ] + [f"Page {i} continuation of Neural Networks for Control." for i in range(6, 85)]
        _create_sample_pdf(pdf_path, pages)

        window = MainWindow()
        doc_pdf = FileService.create_document_item(str(pdf_path))
        window.navigate_to_focus_session(3600, [doc_pdf])
        APP.processEvents()

        ctx = window.focus_session_screen.quiz_manager._context_provider.get_context()
        self.assertIsNotNone(ctx)
        # Should expand beyond pages 1-3 to gather rich context without scanning all 84 pages
        self.assertGreater(len(ctx.text), 1000)
        self.assertNotIn("Page 50", ctx.text)

        with patch("src.services.quiz_service.GeminiService.get_api_key", return_value=""):
            q1 = QuestionGenerator.generate(ctx, [])
            self.assertIsNotNone(q1)
            self.assertEqual(len(q1.options), 4)
            self.assertTrue(0 <= q1.correct_index < 4)

            # Even a compact 667-char slide excerpt alone must succeed and pass validation
            small_ctx = DocumentContext(
                document_name="Unit II Neural Networks for Control.pdf",
                file_type="PDF",
                location_label="Pages 1–3",
                text=pages[2],
            )
            q_small = QuestionGenerator.generate(small_ctx, [q1.question])
            self.assertIsNotNone(q_small)
            self.assertEqual(len(q_small.options), 4)
            ok, reason = QuestionGenerator.validate_question(q_small, small_ctx, [q1.question])
            self.assertTrue(ok, reason)

        window.focus_session_screen.quiz_manager.stop_session()
        window.focus_session_screen.timer_model.stop()
        _close_window(window)

    def test_balanced_question_mix_conceptual_application_and_concept_angles(self):
        # Verify 10-cycle rotation produces 30% RECALL, 40% CONCEPTUAL, 30% APPLICATION
        window = MainWindow()
        qm = window.focus_session_screen.quiz_manager
        cycle_types = []
        for i in range(10):
            qm._quiz_cycle_count = i
            cycle_types.append(qm._next_target_type())
        self.assertEqual(cycle_types.count("RECALL"), 3)
        self.assertEqual(cycle_types.count("CONCEPTUAL"), 4)
        self.assertEqual(cycle_types.count("APPLICATION"), 3)
        _close_window(window)

        # Verify Backpropagation context generates RECALL, CONCEPTUAL, and APPLICATION
        # without repeating the same question or angle, and prioritizes Currently Viewing page
        ctx = DocumentContext(
            document_name="Unit II Neural Networks for Control.pdf",
            file_type="PDF",
            location_label="Pages 5–7",
            text=(
                "[Page 6 (Currently Viewing)]\n"
                "Backpropagation adjusts the weights of a neural network by propagating the error backward through the network.\n"
                "Activation functions introduce non-linearity to enable learning complex control surfaces.\n\n"
                "[Page 5]\n"
                "Feedback control uses sensor measurements to regulate plant behavior dynamically."
            ),
        )

        stats = QuizSessionStats()
        with patch("src.services.quiz_service.GeminiService.get_api_key", return_value=""):
            q_rec = QuestionGenerator.generate(ctx, stats.asked_questions, target_type="RECALL", tested_concepts=stats.tested_concepts)
            self.assertIsNotNone(q_rec)
            self.assertEqual(q_rec.question_type, "RECALL")
            stats.record_answer(True, q_rec.question, question_type=q_rec.question_type, concept_key=q_rec.concept_key)

            q_conc = QuestionGenerator.generate(ctx, stats.asked_questions, target_type="CONCEPTUAL", tested_concepts=stats.tested_concepts)
            self.assertIsNotNone(q_conc)
            self.assertEqual(q_conc.question_type, "CONCEPTUAL")
            self.assertNotEqual(q_conc.question, q_rec.question)
            stats.record_answer(True, q_conc.question, question_type=q_conc.question_type, concept_key=q_conc.concept_key)

            q_app = QuestionGenerator.generate(ctx, stats.asked_questions, target_type="APPLICATION", tested_concepts=stats.tested_concepts)
            self.assertIsNotNone(q_app)
            self.assertEqual(q_app.question_type, "APPLICATION")
            self.assertNotIn(q_app.question, stats.asked_questions)

    def test_quiz_popup_option_wrapping_and_scroll_overflow(self):
        ThemeManager.instance().set_theme("dark")
        short_opt = "Python"
        med_opt = "Backpropagation updates the weights of a neural network."
        long_opt = (
            "Backpropagation is the process of updating the weights of the neural network "
            "using the error calculated from the prediction."
        )
        extra_long_opt = (
            "Backpropagation computes the gradient of the loss function with respect to each "
            "synaptic weight by applying the chain rule layer by layer from output to input."
        )

        q = QuizQuestion(
            question=(
                "How does backpropagation adjust synaptic weights during supervised neural network "
                "training according to the studied control systems material?"
            ),
            options=[short_opt, med_opt, long_opt, extra_long_opt],
            correct_index=2,
            explanation=(
                "Backpropagation propagates prediction errors backward through the network layers "
                "so weights can be updated proportionally to reduce future error."
            ),
            source_doc_name="Unit II Neural Networks for Control.pdf",
            source_location="Pages 4–6",
        )
        stats = QuizSessionStats()
        popup = QuizPopup(q, stats, AnswerValidator)
        popup.answer_submitted.connect(lambda res: stats.record_answer(res.is_correct, q.question))
        popup.show()
        APP.processEvents()

        # Verify each option label receives full wrapped height without horizontal clipping
        for card in popup.option_cards:
            lbl = card.text_lbl
            self.assertTrue(lbl.wordWrap())
            needed_h = lbl.heightForWidth(lbl.width())
            self.assertGreaterEqual(lbl.height(), needed_h)
            self.assertGreater(card.height(), lbl.height())

        # Long option should wrap to a taller card than the short single-line option
        self.assertGreater(popup.option_cards[2].height(), popup.option_cards[0].height())
        self.assertTrue(popup.submit_btn.isVisible())
        self.assertTrue(popup.skip_btn.isVisible())

        # Verify vertical scrolling engages cleanly if content + feedback exceed max dialog height
        popup._on_option_selected(2)
        popup._submit_answer()
        APP.processEvents()
        self.assertTrue(popup.feedback_frame.isVisible())
        self.assertTrue(popup.submit_btn.isVisible())
        self.assertEqual(popup.submit_btn.text(), "Continue Studying")
        popup.close()

    def test_noisy_pdf_artifacts_rejected_and_clean_related_options_generated(self):
        # Simulate noisy PDF extraction with □ symbols, standalone colons, Q.2 exercise fragments,
        # and a clean explanation of the minimum function.
        noisy_text = (
            "[Page 8 (Currently Viewing)]\n"
            "□ Minimum:\n"
            "□ Backpropagation:\n"
            "Q.2 Find output of neural network with weights w1=0.5, w2=-0.3 and bias=0.1.\n"
            "Fig. 2.4 Activation curve\n"
            "Incomplete fragment ending with the\n"
            "□ The minimum function selects the smallest value from the given inputs.\n"
        )
        ctx = DocumentContext(
            document_name="Unit II Neural Networks for Control.pdf",
            file_type="PDF",
            location_label="Pages 6–10",
            text=noisy_text,
        )
        with patch("src.services.quiz_service.GeminiService.get_api_key", return_value=""):
            q = QuestionGenerator.generate(ctx, [], target_type="RECALL")
            self.assertIsNotNone(q)
            self.assertEqual(len(q.options), 4)
            for opt in q.options:
                self.assertNotIn("□", opt)
                self.assertNotIn("Q.2", opt)
                self.assertFalse(opt.endswith(":"))
                self.assertFalse(opt.startswith(("Minimum:", "Backpropagation:")))
                self.assertGreaterEqual(len(opt.split()), 4)
            # Should include the clean minimum function answer and related distractors
            joined = " ".join(q.options).lower()
            self.assertIn("smallest value", joined)
            self.assertTrue("largest value" in joined or "average value" in joined)


if __name__ == "__main__":
    unittest.main(verbosity=2)
