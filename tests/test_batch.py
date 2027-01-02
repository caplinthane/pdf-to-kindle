"""Tests for batch conversion with worker processes."""

import threading

import pymupdf

from pdf_to_kindle.batch import convert_pdfs


def _make_pdf(path, text="Body text for the sample book."):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), text, fontsize=11)
    document.save(path)
    document.close()
    return path


class TestConvertPdfs:
    def test_converts_two_books_in_worker_processes(self, tmp_path):
        first = _make_pdf(tmp_path / "one.pdf")
        second = _make_pdf(tmp_path / "two.pdf")
        progress = []
        summary = convert_pdfs(
            [first, second],
            tmp_path / "out",
            create_epub=True,
            create_azw3=False,
            progress_callback=lambda done, total, name: progress.append(
                (done, total, name)
            ),
            max_workers=2,
        )
        assert sorted(summary["successes"]) == ["one.pdf", "two.pdf"]
        assert summary["failures"] == []
        assert summary["output_root"] == str(tmp_path / "out")
        assert sorted(item["name"] for item in summary["results"]) == [
            "one.pdf",
            "two.pdf",
        ]
        assert all(
            item["formats"] == ["EPUB"] and item["error"] is None
            for item in summary["results"]
        )
        assert sorted(done for done, _, _ in progress) == [1, 2]
        assert all(total == 2 for _, total, _ in progress)
        folders = list((tmp_path / "out").iterdir())
        assert len(folders) == 2
        assert all(list(folder.glob("*.epub")) for folder in folders)

    def test_failure_does_not_stop_other_books(self, tmp_path):
        good = _make_pdf(tmp_path / "good.pdf")
        missing = tmp_path / "missing.pdf"
        summary = convert_pdfs(
            [missing, good],
            tmp_path / "out",
            create_epub=True,
            create_azw3=False,
        )
        assert summary["successes"] == ["good.pdf"]
        assert len(summary["failures"]) == 1
        assert "missing.pdf" in summary["failures"][0]["source"]

    def test_single_worker_runs_in_process(self, tmp_path):
        pdf = _make_pdf(tmp_path / "one.pdf")
        summary = convert_pdfs(
            [pdf],
            tmp_path / "out",
            create_epub=True,
            create_azw3=False,
            max_workers=1,
        )
        assert summary["successes"] == ["one.pdf"]
        assert summary["failures"] == []
        assert summary["cancelled"] is False
        assert summary["total"] == 1

    def test_step_callback_reports_steps(self, tmp_path):
        pdf = _make_pdf(tmp_path / "one.pdf")
        steps = []
        summary = convert_pdfs(
            [pdf],
            tmp_path / "out",
            create_epub=True,
            create_azw3=False,
            max_workers=1,
            step_callback=lambda name, message: steps.append((name, message)),
        )
        assert summary["successes"] == ["one.pdf"]
        assert steps
        assert all(name == "one.pdf" for name, _ in steps)
        assert any("Creating EPUB" in message for _, message in steps)

    def test_cancel_stops_current_book(self, tmp_path):
        pdf = _make_pdf(tmp_path / "one.pdf")
        cancel = threading.Event()

        def on_step(name, message):
            del name
            if "Reading PDF" in message:
                cancel.set()

        summary = convert_pdfs(
            [pdf],
            tmp_path / "out",
            create_epub=True,
            create_azw3=False,
            max_workers=1,
            step_callback=on_step,
            cancel_event=cancel,
        )
        assert summary["cancelled"] is True
        assert summary["successes"] == []
        assert summary["results"] == []
        assert not (tmp_path / "out" / "one").exists()

    def test_cancel_skips_pending_books(self, tmp_path):
        first = _make_pdf(tmp_path / "one.pdf")
        second = _make_pdf(tmp_path / "two.pdf")
        cancel = threading.Event()

        def on_progress(done, total, name):
            del done, total, name
            cancel.set()

        summary = convert_pdfs(
            [first, second],
            tmp_path / "out",
            create_epub=True,
            create_azw3=False,
            max_workers=1,
            progress_callback=on_progress,
            cancel_event=cancel,
        )
        assert summary["cancelled"] is True
        assert summary["successes"] == ["one.pdf"]
        assert summary["total"] == 2
        assert (tmp_path / "out" / "one" / "one.epub").is_file()
        assert not (tmp_path / "out" / "two").exists()
